"""Offline merge for the console companion. Never pass --game to xeRAbora."""

import re
from pathlib import Path

from .storage import Target, check_dir

LIMIT = 16 * 1024**2


class Games:
    def __init__(self, path: Path, root: Path):
        check_dir(path.parent)
        if (
            path.suffix.lower() in (".iso", ".zso", ".chd", ".wl")
            or path.resolve().is_relative_to((root / "RA").resolve())
            or path.resolve() == root.resolve()
        ):
            raise ValueError(f"Unsafe mapping destination: {path}")
        self.target = Target.inspect(path)
        self.original = b""
        self.entries = {}
        self.additions = []
        if self.target.before:
            with path.open("rb") as stream:
                self.original = stream.read(LIMIT + 1)
            if len(self.original) > LIMIT:
                raise ValueError("games file too large")
            for i, line in enumerate(self.original.split(b"\n"), 1):
                if not line.strip():
                    continue
                match = re.fullmatch(rb"([!-~]{1,15})[ \t]+([a-fA-F0-9]{32})[ \t]*\r?", line)
                if not match or len(line) > 125:
                    raise ValueError(f"Malformed games line {i}")
                serial, digest = (v.decode() for v in match.groups())
                if self.entries.setdefault(serial, digest.lower()) != digest.lower():
                    raise ValueError(f"Conflicting games entries for {serial}")

    def add(self, serial, digest):
        if serial in self.entries:
            if self.entries[serial] != digest:
                raise ValueError(f"games already maps {serial} to {self.entries[serial]}")
            return
        self.additions.append(f"{serial} {digest}\n".encode("ascii"))
        self.entries[serial] = digest

    def save(self):
        if self.additions:
            data = self.original
            if data and not data.endswith(b"\n"):
                data += b"\n"
            data += b"".join(self.additions)
            if len(data) > LIMIT:
                raise ValueError("merged games file too large")
            self.target.publish(data)
