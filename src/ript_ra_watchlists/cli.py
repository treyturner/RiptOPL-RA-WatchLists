import argparse
import sys
from importlib.metadata import version
from pathlib import Path

from .identity import SERIAL
from .library import Batch


def serial(value: str) -> str:
    if not SERIAL.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a startup such as SLUS_200.79")
    return value.upper()


def substring(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("expected non-empty filename text")
    return value.casefold()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ript-ra-watchlists",
        allow_abbrev=False,
        description="Prepare PS2 watchlists using the private xeRAbora Test Mode companion.",
        epilog="Filters are additive. Images matching any --serial or --substring are selected once.",
    )
    parser.add_argument(
        "--root",
        required=True,
        type=Path,
        action="append",
        metavar="DIR",
        help="one OPL library containing CD/ or DVD/",
    )
    parser.add_argument(
        "--serial",
        dest="serials",
        action="append",
        type=serial,
        metavar="CODE",
        help="match any listed BOOT2 serial, e.g. SLUS_200.79 (repeatable, case-insensitive)",
    )
    parser.add_argument(
        "--substring",
        dest="substrings",
        action="append",
        type=substring,
        metavar="TEXT",
        help="match any listed substring in the filename (repeatable, case-insensitive)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="inspect locally without writing or contacting xeRAbora",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="request replacements for existing lists, including hashless lists",
    )
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument(
        "--csv",
        dest="csv_path",
        type=Path,
        metavar="FILE",
        help="override the default YYYY-MM-DD_HH-mm-ss.csv in the current directory",
    )
    reports.add_argument("--no-csv", action="store_true", help="skip the CSV report")
    parser.add_argument(
        "--export-games",
        type=Path,
        metavar="FILE",
        help=(
            "merge verified mappings into a stopped gameplay companion's games file or "
            "staging copy (temporary softcore-only workaround for older RiptOPL/NULD kits)"
        ),
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show serial and RA hash for each recognized image"
    )
    parser.add_argument("--version", action="version", version=version("ript-ra-watchlists"))
    args = parser.parse_args(argv)
    if len(args.root) != 1:
        parser.error("supply exactly one --root")
    args.root = args.root[0]
    if args.export_games is not None:
        print(
            "--export-games is a temporary, softcore-only NULD workaround. "
            "xeRAbora 2.6.0 deprecated the games file. Check gameplay compatibility before upgrading.",
            file=sys.stderr,
        )
    try:
        try:
            batch = Batch(**vars(args))
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        return batch.run()
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
