import hashlib
import struct
from pathlib import Path

import pytest

from ript_ra_watchlists.identity import NamingConflict, Volume, both, check_prefix, identify
from ript_ra_watchlists.images import open_image
from ript_ra_watchlists.images.chd import normalize
from ript_ra_watchlists.images.iso import Unsupported

FIXTURES = Path(__file__).resolve().parents[1] / ".build" / "fixtures"


@pytest.mark.parametrize(
    "name",
    [
        "test.iso",
        "test.zso",
        "dvd.chd",
        "MODE1-2048.chd",
        "MODE1-2352.chd",
        "MODE2-2048.chd",
        "MODE2-2336.chd",
        "MODE2-2352.chd",
    ],
)
def test_upstream(name, tmp_path):
    if not (FIXTURES / "test.iso").exists():
        pytest.skip("run tools/generate_fixtures.py")
    iso = (FIXTURES / "test.iso").read_bytes()
    path = tmp_path / ("ゲーム " + name.upper())
    path.write_bytes((FIXTURES / name).read_bytes())
    with open_image(path) as image:
        assert image.size == len(iso)
        result = identify(image)
        assert result.serial == "SLUS_200.64"
        assert result.digest == "01a517e4ad72c6c2654d1b839be7579d"
        for pos, length in [
            (len(iso) - 257, 257),
            (2047, 1024),
            (16381, 32769),
            (0, 51),
            (37053, 140001),
        ]:
            assert image.read_at(pos, length) == iso[pos : pos + length]
        with pytest.raises(ValueError):
            image.read_at(len(iso), 1)


def test_mixed_mode_volume():
    path = FIXTURES / "mixed.chd"
    if not path.exists():
        pytest.skip("run tools/generate_fixtures.py")
    with open_image(path) as image:
        data_sectors = image.size // 2048
        declared = both(image.sector(16), 80)
        assert declared == data_sectors + 301  # Includes the 150-frame audio pregap once.
        assert identify(image).digest == "01a517e4ad72c6c2654d1b839be7579d"
        assert not image.valid_volume_size((declared + 1) * 2048)
        assert not image.valid_volume_size((declared - 150) * 2048)
        assert not image.valid_volume_size(image.disc_frames * 2048)  # CHD padding
        with pytest.raises(ValueError, match="outside logical image"):
            image.sector(data_sectors)

        # Even a valid full-disc declaration cannot authorize an extent in audio.
        root = bytearray(image.sector(16)[156:190])
        root[2:10] = data_sectors.to_bytes(4, "little") + data_sectors.to_bytes(4, "big")
        with pytest.raises(ValueError, match="invalid ISO file extent"):
            Volume(image).extent(root, True)


def test_oversized_single_track_volume(tmp_path, write_iso):
    path = write_iso(tmp_path / "oversized.iso")
    sectors = path.stat().st_size // 2048 + 1
    with path.open("r+b") as stream:
        stream.seek(16 * 2048 + 80)
        stream.write(sectors.to_bytes(4, "little") + sectors.to_bytes(4, "big"))
    with open_image(path) as image, pytest.raises(ValueError, match="invalid volume size"):
        identify(image)


def test_random_access_and_case(tmp_path, write_iso):
    path = write_iso(tmp_path / "Game.Iso", serial="slus_200.64", exe=b"0123456789")
    with path.open("ab") as f:
        f.truncate(64 * 1024**2)
    with open_image(path) as image:
        calls = []
        read = image.read_at
        image.read_at = lambda start, length: calls.append((start, length)) or read(start, length)
        result = identify(image)
    assert sum(n for _, n in calls) < 8192
    assert result.digest == hashlib.md5(b"slus_200.640123456789").hexdigest()
    with pytest.raises(NamingConflict):
        check_prefix("SLUS_999.99.Game.iso", result.serial)


def test_ps1(tmp_path, write_iso):
    with open_image(write_iso(tmp_path / "ps1.iso", cnf=b"BOOT=cdrom:\\SLUS_200.64;1")) as image:
        with pytest.raises(Unsupported):
            identify(image)


@pytest.mark.parametrize("ext", ["iso", "zso", "chd"])
def test_truncated(tmp_path, ext):
    path = tmp_path / ("bad." + ext)
    path.write_bytes(b"short")
    with pytest.raises(ValueError), open_image(path) as image:
        identify(image)


def test_plain_and_bad_index(tmp_path, write_iso):
    data = write_iso(tmp_path / "test.iso").read_bytes()
    count = len(data) // 2048
    header = struct.pack("<4sIQIBBH", b"ZISO", 24, len(data), 2048, 1, 0, 0)
    start = 24 + 4 * (count + 1)
    index = b"".join(struct.pack("<I", 0x80000000 + start + i * 2048) for i in range(count + 1))
    path = tmp_path / "test.zso"
    path.write_bytes(header + index + data)
    with open_image(path) as image:
        assert image.read_at(2011, 123) == data[2011:2134]
    path.write_bytes(header + bytes(len(index)) + data)
    with open_image(path) as image, pytest.raises(ValueError, match="offset"):
        identify(image)


def test_corrupt_iso_and_xa(tmp_path, write_iso):
    path = write_iso(tmp_path / "bad.iso")
    with path.open("r+b") as f:
        f.seek(16 * 2048 + 80)
        f.write(bytes(4))
    with open_image(path) as image, pytest.raises(ValueError, match="extent"):
        identify(image)
    with pytest.raises(Unsupported):
        normalize(b"\0\0\x20\0" * 2 + bytes(2328), b"MODE2")


def test_shifted_ziso_final_index(tmp_path):
    import lz4.block

    shift = 4
    count = 17
    data = bytes(2048)
    chunk = lz4.block.compress(data, store_size=False)
    assert len(chunk) % 16
    header = struct.pack("<4sIQIBBH", b"ZISO", 24, len(data) * count, 2048, 1, shift, 0)
    output = bytearray(header + bytes(4 * (count + 1)))
    for index in range(count):
        output.extend(b"X" * (-len(output) % 16))
        struct.pack_into("<I", output, 24 + 4 * index, len(output) >> shift)
        output.extend(chunk)
    struct.pack_into("<I", output, 24 + 4 * count, len(output) >> shift)
    path = tmp_path / "aligned.zso"
    path.write_bytes(output)
    with open_image(path) as image:
        assert image.read_at(image.size - 4096, 4096) == data * 2
