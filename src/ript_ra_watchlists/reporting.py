"""One outcome per scanned image, with a separate assessment of verified watchlists."""

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .identity import Identity
from .watchlist import NULD_LIMIT, Watchlist


@dataclass
class Candidate:
    path: Path
    game: Identity | None = None
    result: str = ""
    reason: str = ""
    watch: Watchlist | None = None

    @property
    def nuld(self):
        if not self.watch:
            return ""
        if self.watch.direct_bytes > NULD_LIMIT:
            return "unavailable"
        if self.watch.nodes:
            return "partial"
        return "no warning"


def spreadsheet_text(text: str):
    # Filenames and rejection messages may become formulas in spreadsheet apps.
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


@dataclass
class Report:
    rows: list[Candidate]
    counts: Counter = field(default_factory=Counter)
    nuld_counts: Counter = field(default_factory=Counter)
    code: int = 0

    def record(self, category, detail, error=0):
        self.counts[category] += 1
        self.code = max(self.code, error)
        print(f"[{category}] {detail}", flush=True)

    def finish(self, row, category, reason="", error=0):
        row.result = category
        row.reason = str(reason)
        detail = f"{row.path}: {reason}" if row.reason else row.path
        self.record(category, detail, error)

    def assess(self, row):
        watch = row.watch
        self.nuld_counts[row.nuld] += 1
        if row.nuld == "no warning":
            return
        explanation = (
            f"exceeds the {NULD_LIMIT:,}-byte direct read limit"
            if row.nuld == "unavailable"
            else "pointer reads are omitted"
        )
        print(
            f"[NULD {row.nuld}] {row.game.serial}: {watch.direct_bytes} direct bytes, "
            f"{watch.nodes} pointer nodes. {explanation.capitalize()}.",
            flush=True,
        )

    def summary(self):
        totals = ", ".join(f"{key}={n}" for key, n in self.counts.items())
        print(f"Scanned {len(self.rows)} candidates. {totals}")
        if self.nuld_counts:
            statuses = ("no warning", "partial", "unavailable")
            print(
                "NULD (unique lists). " + ", ".join(f"{s}={self.nuld_counts[s]}" for s in statuses)
            )

    def csv_bytes(self):
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            (
                "folder",
                "filename",
                "format",
                "serial",
                "ra_hash",
                "result",
                "reason",
                "direct_bytes",
                "pointer_nodes",
                "nuld_status",
            )
        )
        for row in self.rows:
            writer.writerow(
                (
                    row.path.parent.name,
                    spreadsheet_text(row.path.name),
                    row.path.suffix[1:].lower(),
                    row.game.serial if row.game else "",
                    row.game.digest if row.game else "",
                    row.result,
                    spreadsheet_text(row.reason),
                    row.watch.direct_bytes if row.watch else None,
                    row.watch.nodes if row.watch else None,
                    row.nuld,
                )
            )
        return output.getvalue().encode("utf-8-sig", errors="backslashreplace")
