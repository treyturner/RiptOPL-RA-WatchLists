"""CHD v5 random access. The callbacks keep Unicode paths and file ownership in Python."""

import ctypes as c
import os
import struct
from functools import cache
from pathlib import Path

from .iso import MAX_DISC, SECTOR, BlockImage, Iso, Unsupported

PTR = c.c_void_p
U32 = c.c_uint32
SIZE = c.c_size_t
FRAME = 2448
REV = "72db197125ab29f1ef3bec4066884ec0e10851c8"


class MissingLibrary(RuntimeError):
    pass


class Callbacks(c.Structure):
    _fields_ = [
        ("size", c.CFUNCTYPE(c.c_uint64, PTR)),
        ("read", c.CFUNCTYPE(SIZE, PTR, SIZE, SIZE, PTR)),
        ("close", c.CFUNCTYPE(c.c_int, PTR)),
        ("seek", c.CFUNCTYPE(c.c_int, PTR, c.c_int64, c.c_int)),
    ]

    def __init__(self, raw):
        def read(ptr, width, count, _):
            try:
                length = width * count
                if not width or length > 128 * 1024**2:
                    return 0
                return raw.file.readinto((c.c_char * length).from_address(ptr)) // width
            except (ValueError, OSError, OverflowError):
                return 0

        def seek(_, offset, whence):
            try:
                raw.file.seek(offset, whence)
                return 0
            except (ValueError, OSError, OverflowError):
                return -1

        funcs = [lambda _: raw.size, read, lambda _: 0, seek]
        super().__init__(
            *(kind(func) for (_, kind), func in zip(self._fields_, funcs, strict=True))
        )


@cache
def library():
    native = Path(__file__).resolve().parents[3] / ".native"
    try:
        if (native / "revision").read_text().strip() != REV:
            raise ValueError("wrong library revision")
        lib = c.CDLL(str(native / ("chdr.dll" if os.name == "nt" else "libchdr.so")))
        lib.chd_open_core_file_callbacks.argtypes = [PTR, PTR, c.c_int, PTR, PTR]
        lib.chd_read.argtypes = [PTR, U32, PTR]
        lib.chd_get_header.argtypes = [PTR]
        lib.chd_get_header.restype = c.POINTER(U32)
        lib.chd_get_metadata.argtypes = [PTR, U32, U32, PTR, U32, PTR, PTR, PTR]
        lib.chd_close.argtypes = [PTR]
        lib.chd_close.restype = None
        lib.chd_error_string.argtypes = [c.c_int]
        lib.chd_error_string.restype = c.c_char_p
        return lib
    except (OSError, AttributeError, ValueError) as exc:
        raise MissingLibrary("Run uv run --locked python tools/build_libchdr.py") from exc


def normalize(frame: bytes, mode: bytes) -> bytes:
    if mode in (b"MODE1_RAW", b"MODE2_RAW"):
        if frame[:12] != b"\0" + b"\xff" * 10 + b"\0" or frame[15] != int(mode[4:5]):
            raise ValueError("invalid raw sector header")
        frame = frame[16:]
    if mode in (b"MODE2_RAW", b"MODE2", b"MODE2_FORM_MIX"):
        if frame[:4] != frame[4:8] or frame[2] & 32:
            raise Unsupported("expected Mode 2 Form 1 data")
        frame = frame[8:]
    elif mode not in (b"MODE1", b"MODE1_RAW", b"MODE2_FORM1"):
        raise Unsupported(f"unsupported track {mode!r}")
    return frame[:SECTOR]


class Chd(BlockImage):
    def __init__(self, raw: Iso):
        super().__init__(raw)
        header = raw.read_at(0, 124)
        if header[:16] != struct.pack(">8sII", b"MComprHD", 124, 5):
            raise Unsupported("expected CHD v5")
        self.size, map_pos = struct.unpack_from(">QQ", header, 32)
        self.hunk, self.unit = struct.unpack_from(">II", header, 56)
        if self.unit not in (FRAME, SECTOR):
            raise Unsupported("not a DVD or CD CHD")
        if (
            not 0 < self.size <= MAX_DISC
            or self.size % self.unit
            or not 0 < self.hunk <= 1024**2
            or self.hunk % self.unit
            or self.size > self.hunk * 4_194_304
        ):
            raise ValueError("invalid CHD geometry")
        if any(header[16:20]):
            length = int.from_bytes(raw.read_at(map_pos, 4), "big")
            if length > 64 * 1024**2 or map_pos + 16 + length > raw.size:
                raise ValueError("invalid CHD map")
        self.lib = library()
        self.callbacks = Callbacks(raw)
        self.handle = PTR()

    def check(self, code):
        if code:
            raise ValueError(self.lib.chd_error_string(code).decode())

    def __enter__(self):
        self.check(
            self.lib.chd_open_core_file_callbacks(
                c.byref(self.callbacks), 1, 1, None, c.byref(self.handle)
            )
        )
        try:
            # Check libchdr's decoded hunkbytes (eighth uint32 of chd_header)
            # before passing a writable buffer to the decoder.
            if self.lib.chd_get_header(self.handle)[7] != self.hunk:
                raise ValueError("inconsistent CHD hunk size")
            self.buffer = c.create_string_buffer(self.hunk)
            self.block_size = self.hunk
            self.cached = -1
            if self.unit == FRAME:
                self.track()
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *args):
        self.lib.chd_close(self.handle)

    def track_metadata(self, tag, index):
        buf = c.create_string_buffer(512)
        length = U32()
        status = self.lib.chd_get_metadata(
            self.handle,
            int.from_bytes(tag, "big"),
            index,
            buf,
            len(buf),
            c.byref(length),
            None,
            None,
        )
        if status == 19:  # CHDERR_METADATA_NOT_FOUND
            return None
        self.check(status)
        fields = dict(item.split(b":", 1) for item in buf.value.split())
        if length.value > len(buf) or fields.get(b"TRACK") != str(index + 1).encode():
            raise ValueError("malformed CD track metadata")
        return fields

    def track(self):
        for tag in (b"CHT2", b"CHTR"):
            fields = self.track_metadata(tag, 0)
            if fields is not None:
                break
        else:
            raise Unsupported("missing CD track metadata")
        self.track_tag = tag
        self.disc_frames = self.size // FRAME
        self.mode = fields.get(b"TYPE", b"")
        frames = int(fields.get(b"FRAMES", b"0"))
        stored = fields.get(b"PGTYPE", b"").startswith(b"V")
        self.skip = int(fields.get(b"PREGAP", b"0")) if stored else 0
        if not 0 <= self.skip < frames <= self.disc_frames:
            raise ValueError("invalid track length")
        self.size = (frames - self.skip) * SECTOR
        self.block_size = SECTOR

    def valid_volume_size(self, size: int) -> bool:
        if size <= self.size:
            return True
        if self.unit != FRAME:
            return False

        # Some PS2 CDs declare the entire disc, including following audio tracks.
        # FRAMES already includes stored pregaps. CHD pads each track to four
        # frames, but that padding must never contribute to the ISO sector count.
        sectors = self.size // SECTOR
        padded = (sectors + self.skip + 3) & ~3
        for index in range(1, 100):
            fields = self.track_metadata(self.track_tag, index)
            if fields is None:
                return padded == self.disc_frames and size == sectors * SECTOR
            frames = int(fields.get(b"FRAMES", b"0"))
            if fields.get(b"TYPE") != b"AUDIO" or frames <= 0:
                return False
            sectors += frames
            padded += (frames + 3) & ~3
        return False

    def block(self, index):
        if self.unit == SECTOR:
            self.check(self.lib.chd_read(self.handle, index, self.buffer))
            return self.buffer.raw
        hunk, start = divmod((index + self.skip) * FRAME, self.hunk)
        if hunk != self.cached:
            self.check(self.lib.chd_read(self.handle, hunk, self.buffer))
            self.cached = hunk
        return normalize(self.buffer[start : start + FRAME], self.mode)
