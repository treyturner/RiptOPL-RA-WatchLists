"""Build the exact native library used by the CHD reader."""

import ctypes
import os
import shutil
import subprocess

from sources import BUILD, ROOT, source_tree

REV = "72db197125ab29f1ef3bec4066884ec0e10851c8"
SHA = "e4978b4701cba7e429789c8db51af32c8b0032f85f51c140def49556eafd867d"


def main():
    src = source_tree("rtissera/libchdr", REV, SHA)
    out = BUILD / ("libchdr-build-" + REV)
    subprocess.run(
        [
            "cmake",
            "-S",
            src,
            "-B",
            out,
            "-DCMAKE_BUILD_TYPE=Release",
            "-DBUILD_SHARED_LIBS=ON",
            "-DCHDR_WANT_TESTS=OFF",
            "-DCHDR_WANT_RAW_DATA_SECTOR=ON",
            "-DCHDR_WANT_SUBCODE=ON",
            "-DCHDR_VERIFY_BLOCK_CRC=ON",
        ],
        check=True,
    )
    subprocess.run(
        ["cmake", "--build", out, "--config", "Release", "--target", "chdr", "--parallel", "4"],
        check=True,
    )
    name = "chdr.dll" if os.name == "nt" else "libchdr.so"
    native = ROOT / ".native"
    native.mkdir(exist_ok=True)
    path = native / name
    shutil.copyfile(next(out.rglob(name)), path)
    lib = ctypes.CDLL(str(path))
    for symbol in [
        "chd_open_core_file_callbacks",
        "chd_read",
        "chd_get_header",
        "chd_get_metadata",
        "chd_close",
    ]:
        getattr(lib, symbol)
    lib.chd_error_string.restype = ctypes.c_char_p
    if not lib.chd_error_string(0):
        raise RuntimeError("libchdr ABI probe failed")
    (native / "revision").write_text(REV + "\n")
    print(f"Built {path} from libchdr {REV}")


if __name__ == "__main__":
    main()
