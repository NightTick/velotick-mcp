"""Read PolyMicro interpretations from the current outcome and matrix tables."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .documents import Documents
from .transport import require

CODES = (
    "FILLED",
    "CANCELED_BEFORE_SEND",
    "TAKEN_BEFORE_SEND",
    "CANCELED_IN_FLIGHT",
    "TAKEN_IN_FLIGHT",
    "NOT_MARKETABLE",
    "QUEUE_NOT_REACHED",
    "REJECTED",
    "UNKNOWN",
)


def _section(text: str, heading: str) -> str:
    marker = f"\n## {heading}\n"
    require(text.count(marker) == 1)
    return text.split(marker)[1].split("\n## ", 1)[0].strip()


def _rows(text: str, heading: str, width: int) -> list[list[str]]:
    lines = [line for line in _section(text, heading).splitlines() if line.startswith("|")]
    require(len(lines) > 2 and lines[1].startswith("| ---"))
    # P(Win|Filled) has a literal pipe. Only spaced column separators delimit cells.
    rows = [
        [
            v.strip(" `").replace(r"\_", "_").replace(r"\*", "*")
            for v in line.strip("| ").split(" | ")
        ]
        for line in lines[2:]
    ]
    require(all(len(row) == width for row in rows))
    return rows


def explain(docs: Documents, code: str | None = None) -> dict:
    if code is not None:
        code = code.upper()
        require(code in CODES, "unknown_outcome")
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes, matrices = pool.map(docs.read, ("tca/outcomes.md", "tca/matrices.md"))
    codes = _rows(outcomes["markdown"], "Outcome codes", 3)
    require(len(codes) == len(CODES) and {r[0] for r in codes} == set(CODES))
    fields = {row[0]: row[-1] for row in _rows(outcomes["markdown"], "Verdict fields", 5)}
    stats = _rows(matrices["markdown"], "Statistical matrices", 3)
    require(len(stats) == 5)
    bounds = _section(matrices["markdown"], "Queue bounds")
    require(all(k in fields for k in ("gap_affected", "certainty_grade", "queue_ahead_bounds")))
    require(all(v in bounds for v in ("front-first", "log-weighted", "back-first")))
    return {
        "outcomes": [
            {"outcome_code": key, "role": role, "meaning": meaning}
            for key, role, meaning in codes
            if code is None or code == key
        ],
        "matrices": [
            {"title": title, "group_by": group, "metrics": metrics}
            for title, group, metrics in stats
        ],
        "gap_affected": fields["gap_affected"],
        "certainty_grade": fields["certainty_grade"],
        "queue_ahead_bounds": fields["queue_ahead_bounds"],
        "queue_model": bounds,
        "sources": [outcomes["source"], matrices["source"]],
    }
