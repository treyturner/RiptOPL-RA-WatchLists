import struct

import pytest


@pytest.fixture
def make_list():
    def build(digest="a" * 32, count=1, tail=b""):
        return (
            struct.pack("<4sIII", b"RAWL", 1, count, count * 2)
            + struct.pack("<I", 0x20000020) * count
            + tail
            + (b"RAH1" + digest.encode() if digest else b"")
        )

    return build


@pytest.fixture
def write_iso():
    import io

    import pycdlib

    def write(path, serial="SLUS_200.64", exe=b"\x7fELFexample", cnf=None):
        if cnf is None:
            cnf = f"BOOT2 = cdrom0:\\{serial};1\r\n".encode()
        disc = pycdlib.PyCdlib()
        disc.new(interchange_level=3)
        for filename, data in [("SYSTEM.CNF", cnf), (serial.upper(), exe)]:
            disc.add_fp(io.BytesIO(data), len(data), iso_path=f"/{filename};1")
        disc.write(str(path))
        disc.close()
        return path

    return write
