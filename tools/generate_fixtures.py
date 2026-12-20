"""Generate the synthetic rcheevos PS2 test case and its compressed variants (Linux)."""

import ctypes
import io
import os
import subprocess
import sys

import pycdlib
from sources import BUILD, download, source_tree

OUT = BUILD / "fixtures"
ISO = OUT / "test.iso"
HASH = "01a517e4ad72c6c2654d1b839be7579d"


def reference():
    src = source_tree(
        "RetroAchievements/rcheevos",
        "1376722fa59c223a7e7e79edc978e1c5fb6f74aa",
        "2b25f5989e5227d2b722cb938ea8f13a3743f6a47a22f31f53614a8b49e6a703",
    )
    lib = BUILD / "reference.so"
    subprocess.run(
        [
            "cc",
            "-shared",
            "-fPIC",
            "-O2",
            "-I",
            src / "include",
            *src.glob("src/hash/*.c"),
            *src.glob("src/util/*.c"),
            src / "test/hash/hash_data.c",
            "-o",
            lib,
        ],
        check=True,
    )
    rc = ctypes.CDLL(str(lib))
    exe = ctypes.create_string_buffer(0x07D800)
    rc.fill_image(exe, ctypes.c_size_t(len(exe)))
    exe[:4] = b"\x7fELF"
    disc = pycdlib.PyCdlib()
    disc.new(interchange_level=3)
    for filename, data in [
        ("SYSTEM.CNF", b"BOOT2 = cdrom0:\\SLUS_200.64;1\n"),
        ("SLUS_200.64", exe.raw),
    ]:
        disc.add_fp(io.BytesIO(data), len(data), iso_path=f"/{filename};1")
    disc.write(str(ISO))
    disc.close()
    if ISO.stat().st_size % 4096 == 0:
        with ISO.open("ab") as output:
            output.write(bytes(2048))
    rc.rc_hash_init_default_cdreader()
    check_hash(rc, ISO)
    return rc


def check_hash(rc, path):
    digest = ctypes.create_string_buffer(33)
    if (
        not rc.rc_hash_generate_from_file(digest, 21, os.fsencode(path))
        or digest.value.decode() != HASH
    ):
        raise RuntimeError(f"Unexpected rcheevos PS2 reference {digest.value!r}")


def cd(mode, rc, audio_frames=0):
    data = bytearray(ISO.read_bytes())
    if audio_frames:
        sectors = len(data) // 2048 + audio_frames
        start = 16 * 2048 + 80
        data[start : start + 8] = sectors.to_bytes(4, "little") + sectors.to_bytes(4, "big")
    binary = BUILD / "data.bin"
    with binary.open("wb") as stream:
        for pos in range(0, len(data), 2048):
            sector = data[pos : pos + 2048]
            if mode.endswith("2352"):
                # rcheevos derives the first sector from the raw header's BCD time.
                seconds, frame = divmod(150 + pos // 2048, 75)
                msf = bytes((n // 10) * 16 + n % 10 for n in (*divmod(seconds, 60), frame))
                stream.write(b"\x00" + b"\xff" * 10 + b"\x00" + msf + bytes([int(mode[4])]))
            if mode.startswith("MODE2") and not mode.endswith("2048"):
                stream.write(b"\0\0\x08\0" * 2)
            stream.write(sector)
            stream.write(bytes(-stream.tell() % int(mode[6:])))
    cue = BUILD / "data.cue"
    name = mode.replace("/", "-") + ".chd"
    tracks = f'FILE "data.bin" BINARY\n  TRACK 01 {mode}\n    INDEX 01 00:00:00\n'
    if audio_frames:
        name = "mixed.chd"
        (BUILD / "audio.bin").write_bytes(bytes(audio_frames * 2352))
        tracks += 'FILE "audio.bin" BINARY\n  TRACK 02 AUDIO\n    INDEX 00 00:00:00\n    INDEX 01 00:02:00\n'
    cue.write_text(tracks)
    if audio_frames:
        check_hash(rc, cue)
    subprocess.run(
        ["chdman", "createcd", "-i", cue, "-o", OUT / name, "-f"],
        check=True,
    )


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rc = reference()
    ziso = download(
        "ziso.py",
        "https://raw.githubusercontent.com/NathanNeurotic/RiptOPL/e098e0b1c201f7c6c84b11a374e4daa3ca1531ce/tools/pc/ziso.py",
        "8da0820db6aad7fbdad55e8d643fd4dc86a0e7d8cb1fa20c9ab3455b0fa4d0ca",
    )
    subprocess.run([sys.executable, ziso, "-c", "1", "-a", "4", ISO, OUT / "test.zso"], check=True)
    subprocess.run(["chdman", "createdvd", "-i", ISO, "-o", OUT / "dvd.chd", "-f"], check=True)
    for mode in ["MODE1/2048", "MODE1/2352", "MODE2/2352", "MODE2/2336", "MODE2/2048"]:
        cd(mode, rc)
    cd("MODE2/2352", rc, audio_frames=301)


if __name__ == "__main__":
    main()
