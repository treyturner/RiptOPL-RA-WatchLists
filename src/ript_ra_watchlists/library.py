"""Inventory the whole library before allowing any publication."""

import stat
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import companion, watchlist, xerabora
from .identity import Identity, NamingConflict, check_prefix, identify
from .images import open_image
from .images.chd import MissingLibrary
from .images.iso import Unsupported
from .mappings import Games
from .storage import Watchlists, check_dir

BENIGN = {"unknown image", "unsupported revision", "no set"}


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)
    code: int = 0

    def record(self, category, detail, error=0):
        self.counts[category] += 1
        self.code = max(self.code, error)
        print(f"[{category}] {detail}", flush=True)


def discover(root: Path):
    check_dir(root)
    folders = [d for d in (root / "CD", root / "DVD") if check_dir(d, optional=True)]
    if not folders:
        raise ValueError("Expected CD/ or DVD/ under --root")
    return sorted(
        p for d in folders for p in d.iterdir() if p.suffix.lower() in (".iso", ".zso", ".chd")
    )


def inventory(paths, report, verbose):
    seen = {}
    groups = defaultdict(list)
    blocked = set()
    for i, path in enumerate(paths, 1):
        print(f"[{i}/{len(paths)}] {path}", flush=True)
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                report.record("ignored non-file", path)
                continue
            key = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if info.st_nlink > 1 and info.st_ino and key in seen:
                game = seen[key]
            else:
                with open_image(path) as image:
                    game = identify(image)
                if info.st_nlink > 1 and info.st_ino:
                    seen[key] = game
            if verbose:
                print(f"  {game.serial} {game.digest}")
            try:
                check_prefix(path.name, game.serial)
            except NamingConflict:
                blocked.update([path.name[:11].upper(), game.serial.upper()])
                raise
            groups[game.serial.upper()].append((game, path))
        except NamingConflict as exc:
            report.record("conflict", f"{path}: {exc}", 1)
        except Unsupported as exc:
            report.record("unsupported image", f"{path}: {exc}")
        except MissingLibrary as exc:
            report.record("dependency failure", f"{path}: {exc}", 4)
        except (OSError, ValueError) as exc:
            report.record("image error", f"{path}: {exc}", 1)

    unique = []
    for key, items in groups.items():
        game, first = items[0]
        if key in blocked or any(other != game for other, _ in items):
            for other, path in items:
                report.record("conflict", f"{path}: {other.serial} {other.digest}", 1)
            continue
        for _, path in items[1:]:
            report.record("duplicate", f"{path} matches {first}")
        unique.append(game)
    return unique


class Batch:
    def __init__(
        self, root: Path, *, refresh=False, dry_run=False, export_games=None, verbose=False
    ):
        self.paths = discover(root)
        self.store = Watchlists(root / "RA")
        self.games = Games(export_games, root) if export_games else None
        self.report = Report()
        self.refresh = refresh
        self.dry_run = dry_run
        self.verbose = verbose
        self.connected = False
        self.stopped = False
        self.failures = 0

    def retrieve(self, game: Identity):
        if self.stopped:
            self.report.record("deferred", game.serial, 1)
            return None
        try:
            if not self.connected:
                xerabora.discover()
                self.connected = True
            else:
                time.sleep(0.5)
            data = xerabora.fetch(game.digest, game.serial)
            result = watchlist.validate(data, game.digest)
            self.failures = 0
            return data, result
        except companion.CompanionError as exc:
            self.report.record(
                "companion failure", exc, 4 if isinstance(exc, companion.Incompatible) else 3
            )
            self.stopped = True
        except xerabora.Rejected as exc:
            self.report.record(
                exc.category, f"{game.serial}: {exc}", int(exc.category not in BENIGN)
            )
            self.failures = self.failures + 1 if exc.category == "upstream failure" else 0
        except OSError as exc:
            self.report.record("network failure", f"{game.serial}: {exc}", 1)
            self.failures += 1
        except (xerabora.ProtocolError, ValueError) as exc:
            self.report.record("protocol failure", f"{game.serial}: {exc}", 1)
        if self.failures >= 3:
            self.stopped = True
            self.report.record("companion failure", "Three consecutive service failures", 3)
        return None

    def process(self, game: Identity):
        serial = game.serial
        target, current = self.store.current(serial, game.digest)
        if current and not self.refresh:
            if not current.digest:
                self.report.record(
                    "unverified legacy", f"{target.path} has no hash. Review before --refresh", 1
                )
                return
            self.report.record("existing", target.path)
        elif self.dry_run:
            self.report.record("would refresh" if target.before else "would request", target.path)
        elif downloaded := self.retrieve(game):
            data, result = downloaded
            self.store.publish(target, data, game.digest)
            current = result
            self.report.record("refreshed" if target.before else "generated", target.path)
        if current and current.digest:
            if current.nodes or current.direct_bytes > watchlist.NULD_LIMIT:
                self.report.record(
                    "NULD warning",
                    f"{serial}: {current.direct_bytes} direct bytes, {current.nodes} pointer nodes",
                )
            if self.games:
                try:
                    self.games.add(serial, game.digest)
                except ValueError as exc:
                    self.report.record("mapping conflict", exc, 1)

    def run(self):
        for game in inventory(self.paths, self.report, self.verbose):
            try:
                self.process(game)
            except NamingConflict as exc:
                self.report.record("conflict", exc, 1)
            except (OSError, ValueError) as exc:
                self.report.record("storage failure", f"{game.serial}: {exc}", 1)
        if self.games:
            count = len(self.games.additions)
            if self.dry_run:
                print(f"Would add {count} mappings from existing verified watchlists")
            else:
                try:
                    self.games.save()
                    print(f"Added {count} mappings to {self.games.target.path}")
                except (OSError, ValueError) as exc:
                    self.report.record("mapping failure", exc, 1)
        summary = ", ".join(f"{key}={n}" for key, n in self.report.counts.items())
        print(f"Scanned {len(self.paths)} candidates. {summary}")
        return self.report.code
