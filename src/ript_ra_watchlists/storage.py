"""Conservative filesystem operations shared by watchlists and mapping exports."""

import os
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import watchlist
from .identity import NamingConflict


def check_dir(path: Path, optional=False) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return False
        raise
    if not stat.S_ISDIR(info.st_mode) or path.is_junction():
        raise ValueError(f"Expected a real directory: {path}")
    return True


def status(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
        raise ValueError(f"Refusing linked or non-regular file: {path}")
    return info


@dataclass(frozen=True)
class Target:
    path: Path
    before: os.stat_result | None

    @classmethod
    def inspect(cls, path):
        return cls(path, status(path))

    def unchanged(self):
        current = status(self.path)
        if current is None and self.before is None:
            return
        # Reading may update access time.
        fields = (
            "st_dev",
            "st_ino",
            "st_size",
            "st_mtime_ns",
            "st_ctime_ns",
            "st_mode",
            "st_uid",
            "st_gid",
        )
        if (
            not current
            or not self.before
            or any(getattr(current, k) != getattr(self.before, k) for k in fields)
        ):
            raise OSError(f"Output changed during run: {self.path}")

    def publish(self, data: bytes, *, mode=0o600):
        check_dir(self.path.parent)
        self.unchanged()
        tmp = self.path.parent / f".ript-{uuid.uuid4().hex}"
        # Let the filesystem apply its normal umask / share policy to new lists.
        # Existing targets remain private while staging until ownership is set.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(tmp, flags, 0o600 if self.before else mode)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                if self.before and os.name == "posix":
                    own = os.fstat(fd)
                    if (own.st_uid, own.st_gid) != (self.before.st_uid, self.before.st_gid):
                        os.fchown(fd, self.before.st_uid, self.before.st_gid)
                    mode = stat.S_IMODE(self.before.st_mode) & 0o777
                    if stat.S_IMODE(own.st_mode) != mode:
                        os.fchmod(fd, mode)
                os.fsync(fd)
            with tmp.open("rb") as staged:
                if staged.read(len(data) + 1) != data:
                    raise OSError("Staged file differs from expected data")
            self.unchanged()
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)


class Watchlists:
    def __init__(self, directory: Path):
        self.directory = directory
        self.names = {}
        if check_dir(directory, optional=True):
            for path in directory.iterdir():
                if path.suffix.lower() == ".wl":
                    self.names.setdefault(path.name.casefold(), []).append(path)

    def current(self, serial: str, digest: str) -> tuple[Target, watchlist.Watchlist | None]:
        name = serial + ".wl"
        candidates = self.names.get(name.casefold(), [])
        if len(candidates) > 1 or (candidates and candidates[0].name not in (name, serial + ".WL")):
            raise NamingConflict(f"ambiguous filename for {name}")
        target = Target.inspect(candidates[0] if candidates else self.directory / name)
        if not target.before:
            return target, None
        with target.path.open("rb") as source:
            data = source.read(watchlist.MAX_FILE + 1)
        try:
            current = watchlist.validate(data)
        except ValueError:
            return target, None
        if current.digest and current.digest != digest:
            raise NamingConflict(f"{target.path} belongs to {current.digest}, image is {digest}")
        return target, current

    def publish(self, target: Target, data: bytes, digest: str):
        watchlist.validate(data, digest)
        self.directory.mkdir(exist_ok=True)
        target.publish(data, mode=0o666)
