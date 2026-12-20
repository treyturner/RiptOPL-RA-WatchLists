"""Inventory the whole library before allowing any publication."""

import stat
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import companion, watchlist, xerabora
from .identity import (
    NamingConflict,
    UnsupportedStartup,
    Volume,
    boot_path,
    check_prefix,
    filename_startup,
    identify,
)
from .images import open_image
from .images.chd import MissingLibrary
from .images.iso import Unsupported
from .mappings import Games
from .reporting import Candidate, Report
from .storage import Target, Watchlists, check_dir

BENIGN = {"unknown image", "unsupported revision", "no set"}


def discover(root: Path):
    check_dir(root)
    folders = [d for d in (root / "CD", root / "DVD") if check_dir(d, optional=True)]
    if not folders:
        raise ValueError("Expected CD/ or DVD/ under --root")
    return sorted(
        p for d in folders for p in d.iterdir() if p.suffix.lower() in (".iso", ".zso", ".chd")
    )


def matches_filename(path, substrings):
    name = path.name.casefold()
    return any(term in name for term in substrings)


def select(paths, serials, substrings):
    """Also retain unselected paths that could collide with a selected startup."""
    if not serials and not substrings:
        return paths, {}
    names = {p for p in paths if matches_filename(p, substrings)}
    if not names and not serials:
        return [], {}
    if len(names) == len(paths):
        return paths, {}

    selected = []
    peers = defaultdict(list)
    print(f"Checking startup codes across {len(paths)} candidates for conflicts", flush=True)
    for path in paths:
        prefix = filename_startup(path.name).upper()
        if path in names or prefix in serials:
            # Inventory verifies BOOT2 and reports errors for these paths.
            selected.append(path)
            continue
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                continue
            with open_image(path) as image:
                startup = boot_path(Volume(image)).decode("ascii").upper()
        except MissingLibrary:
            if serials:
                selected.append(path)
                continue
            startup = ""
        except (OSError, ValueError):
            startup = ""
        if startup in serials:
            selected.append(path)
        else:
            for key in {startup, prefix} - {""}:
                peers[key].append(path)
    return selected, peers


def check_peers(game, paths):
    for path in paths:
        try:
            with open_image(path) as image:
                other = identify(image)
            check_prefix(path.name, other.serial)
        except (OSError, ValueError, MissingLibrary) as exc:
            raise NamingConflict(f"Cannot verify competing image {path}: {exc}") from exc
        if other != game:
            raise NamingConflict(
                f"{game.digest} and {path} ({other.digest}) share RA/{game.serial}.wl. "
                "Keep one identity per root."
            )


def inventory(report, verbose, peers, serials, substrings):
    seen = {}
    groups = defaultdict(list)
    blocked = {}
    for i, row in enumerate(report.rows, 1):
        path = row.path
        print(f"[{i}/{len(report.rows)}] {path}", flush=True)
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                report.finish(row, "ignored non-file")
                continue
            key = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if info.st_nlink > 1 and info.st_ino and key in seen:
                game = seen[key]
            else:
                with open_image(path) as image:
                    game = identify(image)
                if info.st_nlink > 1 and info.st_ino:
                    seen[key] = game
            row.game = game
            if verbose:
                print(f"  {game.serial} {game.digest}")
            try:
                check_prefix(path.name, game.serial)
            except NamingConflict:
                blocked[path.name[:11].upper()] = blocked[game.serial.upper()] = path
                raise
            if (
                serials
                and game.serial.upper() not in serials
                and not matches_filename(path, substrings)
            ):
                raise NamingConflict("startup changed during scan")
            groups[game.serial.upper()].append(row)
        except NamingConflict as exc:
            report.finish(row, "conflict", exc, 1)
        except Unsupported as exc:
            if isinstance(exc, UnsupportedStartup):
                row.game = exc.game
            report.finish(row, "unsupported image", exc)
        except MissingLibrary as exc:
            report.finish(row, "dependency failure", exc, 4)
        except (OSError, ValueError) as exc:
            report.finish(row, "image error", exc, 1)

    for key, items in groups.items():
        first = items[0]
        if key in blocked:
            for row in items:
                report.finish(
                    row, "conflict", f"{key} blocked by filename mismatch on {blocked[key]}", 1
                )
        elif any(row.game != first.game for row in items):
            message = (
                f"Multiple identities share RA/{first.game.serial}.wl. "
                "Keep only one identity in this root's CD/ and DVD/ or use separate roots."
            )
            for row in items:
                report.finish(row, "conflict", f"{row.game.digest}. {message}", 1)
        else:
            try:
                check_peers(first.game, peers.get(key, ()))
            except NamingConflict as exc:
                for row in items:
                    report.finish(row, "conflict", exc, 1)
                continue
            yield items


def default_csv_path() -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = Path(f"{stamp}.csv")
    suffix = 0
    while path.exists(follow_symlinks=False):
        suffix += 1
        path = Path(f"{stamp}_{suffix}.csv")
    return path


class Batch:
    def __init__(
        self,
        root: Path,
        *,
        serials=None,
        substrings=None,
        refresh=False,
        dry_run=False,
        export_games=None,
        csv_path=None,
        no_csv=False,
        verbose=False,
    ):
        self.paths = discover(root)
        self.serials = set(serials or ())
        self.substrings = substrings or ()
        self.report = Report([])
        self.store = Watchlists(root / "RA")
        self.games = Games(export_games, root) if export_games else None
        self.csv = None
        if csv_path is None and not no_csv and not dry_run:
            csv_path = default_csv_path()
        if csv_path is not None:
            check_dir(csv_path.parent)
            if (
                csv_path.suffix.lower() != ".csv"
                or csv_path.resolve().is_relative_to(self.store.directory.resolve())
                or (export_games and csv_path.resolve() == export_games.resolve())
            ):
                raise ValueError("Use a separate .csv file outside RA/ for --csv")
            self.csv = Target.inspect(csv_path)
        self.refresh = refresh
        self.dry_run = dry_run
        self.verbose = verbose
        self.connected = False
        self.stop_reason = None
        self.failures = 0

    def retrieve(self, row: Candidate):
        game = row.game
        if self.stop_reason:
            self.report.finish(row, "deferred", self.stop_reason, 1)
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
            self.report.finish(
                row, "companion failure", exc, 4 if isinstance(exc, companion.Incompatible) else 3
            )
            self.stop_reason = f"Stopped at {game.serial}: {exc}"
        except xerabora.Rejected as exc:
            self.report.finish(row, exc.category, exc, int(exc.category not in BENIGN))
            self.failures = self.failures + 1 if exc.category == "upstream failure" else 0
        except OSError as exc:
            self.report.finish(row, "network failure", exc, 1)
            self.failures += 1
        except (xerabora.ProtocolError, ValueError) as exc:
            self.report.finish(row, "protocol failure", exc, 1)
        if self.failures >= 3:
            self.stop_reason = (
                f"Three consecutive service failures ending at {game.serial}: {row.reason}"
            )
            self.report.record("companion failure", self.stop_reason, 3)
        return None

    def process(self, row: Candidate):
        game = row.game
        serial = game.serial
        target, current = self.store.current(serial, game.digest)
        if current and current.digest:
            row.watch = current
        if current and not self.refresh:
            if not current.digest:
                self.report.finish(
                    row,
                    "unverified legacy",
                    f"{target.path} has no hash. Review before --refresh",
                    1,
                )
                return
            self.report.finish(row, "existing", target.path)
        elif self.dry_run:
            self.report.finish(
                row, "would refresh" if target.before else "would request", target.path
            )
        elif downloaded := self.retrieve(row):
            data, result = downloaded
            self.store.publish(target, data, game.digest)
            row.watch = result
            self.report.finish(row, "refreshed" if target.before else "generated", target.path)
        if row.watch and self.games:
            try:
                self.games.add(serial, game.digest)
            except ValueError as exc:
                self.report.record("mapping conflict", exc, 1)

    def run(self):
        paths, peers = select(self.paths, self.serials, self.substrings)
        if not paths and (self.serials or self.substrings):
            print("No images matched the filters.")
        self.report.rows = [Candidate(path) for path in paths]
        groups = inventory(self.report, self.verbose, peers, self.serials, self.substrings)
        for row, *duplicates in groups:
            try:
                self.process(row)
            except NamingConflict as exc:
                self.report.finish(row, "conflict", exc, 1)
            except (OSError, ValueError) as exc:
                self.report.finish(row, "storage failure", exc, 1)
            if row.watch:
                self.report.assess(row)
            for other in duplicates:
                other.watch = row.watch
                self.report.finish(other, "duplicate", f"Matches {row.path} ({row.result})")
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
        if self.csv:
            if self.dry_run:
                print(f"Dry run. Skipping CSV report {self.csv.path}")
            else:
                try:
                    self.csv.publish(self.report.csv_bytes())
                    print(f"Wrote CSV report to {self.csv.path}")
                except (OSError, ValueError) as exc:
                    self.report.record("report failure", exc, 1)
        self.report.summary()
        if self.stop_reason:
            print(self.stop_reason)
        return self.report.code
