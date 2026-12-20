"""Read only the ISO9660 paths needed by the PS2 rcheevos hash."""

import hashlib
import re
import struct
from dataclasses import dataclass

from .images.iso import SECTOR, Iso, Unsupported

MAX_EXEC = 64 * 1024**2
SERIAL = re.compile(r"[A-Za-z]{4}_[0-9]{3}\.[0-9]{2}")


class NamingConflict(ValueError):
    pass


@dataclass(frozen=True)
class Identity:
    boot: str
    serial: str
    digest: str


class UnsupportedStartup(Unsupported):
    def __init__(self, game: Identity):
        self.game = game
        super().__init__(f"RiptOPL startup not representable: {game.boot!r} ({game.digest})")


def both(record, offset):
    (value,) = struct.unpack_from("<I", record, offset)
    if value != int.from_bytes(record[offset + 4 : offset + 8], "big"):
        raise ValueError("inconsistent ISO extent")
    return value


class Volume:
    def __init__(self, image: Iso):
        self.image = image
        pvd = image.sector(16)
        if pvd[:7] != b"\x01CD001\x01":
            raise Unsupported("no ISO9660 primary volume")
        if pvd[128:132] != b"\0\x08\x08\0":
            raise Unsupported("expected 2048-byte sectors")
        declared = both(pvd, 80) * SECTOR
        if declared < 17 * SECTOR or not image.valid_volume_size(declared):
            raise ValueError(
                f"invalid volume size ({declared // SECTOR} declared, "
                f"{image.size // SECTOR} readable sectors)"
            )
        # A mixed-mode disc may count audio in the PVD, never in file extents.
        self.size = min(declared, image.size)
        self.root = self.extent(pvd[156:190], True)
        self.directories = {}

    def extent(self, record, directory):
        if len(record) < 34 or record[0] < 34 or bool(record[25] & 2) != directory:
            raise ValueError("invalid ISO directory record")
        if record[25] & 128 or record[26:28] != b"\0\0":
            raise Unsupported("multi-extent or interleaved boot path")
        pos = (both(record, 2) + record[1]) * SECTOR
        size = both(record, 10)
        if not size or pos + size > self.size or (directory and size > 8 * 1024**2):
            raise ValueError("invalid ISO file extent")
        return pos, size

    def find(self, path: bytes):
        directory = self.root
        names = path.split(b"\\")
        for i, name in enumerate(names):
            if not name or name in (b".", b".."):
                raise ValueError("invalid boot path")
            directory = self.lookup(directory, name.upper(), i + 1 < len(names))
        return directory

    def lookup(self, directory, name, is_dir):
        pos, size = directory
        for offset in range(0, size, SECTOR):
            key = pos + offset
            if key not in self.directories:
                if len(self.directories) >= 4096:
                    raise ValueError("excessive ISO directory data")
                self.directories[key] = self.image.read_at(key, min(SECTOR, size - offset))
            sector = self.directories[key]
            cursor = 0
            while cursor < len(sector) and sector[cursor]:
                length = sector[cursor]
                record = sector[cursor : cursor + length]
                if length < 34 or len(record) != length or not 1 <= record[32] <= length - 33:
                    raise ValueError("malformed ISO directory")
                if record[33 : 33 + record[32]].split(b";")[0].upper() == name:
                    return self.extent(record, is_dir)
                cursor += length
        raise Unsupported(f"missing ISO file {name!r}")


def boot_path(volume: Volume) -> bytes:
    start, size = volume.find(b"SYSTEM.CNF")
    cnf = volume.image.read_at(start, min(size, 2047)).split(b"\0", 1)[0]
    entries = re.findall(rb"^BOOT2\s*=\s*([^;\s]+)", cnf, re.MULTILINE)
    if not entries:
        raise Unsupported("no PS2 BOOT2 entry")
    if len(entries) != 1:
        raise NamingConflict("ambiguous BOOT2 entries")
    boot = entries[0].removeprefix(b"cdrom0:").lstrip(b"\\")
    if len(boot) > 63 or not boot.isascii():
        raise Unsupported("unsupported BOOT2 name")
    return boot


def identify(image: Iso) -> Identity:
    volume = Volume(image)
    boot = boot_path(volume)
    pos, length = volume.find(boot)
    # rcheevos includes the original boot path, preserving its case.
    digest = hashlib.md5(boot, usedforsecurity=False)
    for offset in range(0, min(length, MAX_EXEC), 65536):
        digest.update(image.read_at(pos + offset, min(65536, length - offset)))
    name = boot.decode("ascii")
    game = Identity(name, name if SERIAL.fullmatch(name) else "", digest.hexdigest())
    if not game.serial or length > MAX_EXEC:
        raise UnsupportedStartup(game)
    return game


def filename_startup(filename: str) -> str:
    # Match RiptOPL's positional legacy-name test, even for malformed prefixes.
    if len(filename) >= 17 and filename[4] == "_" and filename[8] == filename[11] == ".":
        return filename[:11]
    return ""


def check_prefix(filename: str, serial: str):
    prefix = filename_startup(filename)
    if prefix and prefix != serial:
        raise NamingConflict(f"filename startup {prefix!r} differs from BOOT2 {serial}")
