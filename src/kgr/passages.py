"""Cut each paper's text down to the passages that could describe crystal growth.

Why this module exists: a preprint is 30,000 to 120,000 characters, and the growth
recipe, when there is one, takes a few hundred. A reader (person or model) given
the whole paper spends most of its effort on physics that cannot matter for the
record, and a reader given too little misses the recipe. This module keeps every
stretch of text near a word that growth paragraphs use, ranks the stretches by how
many strong signs of a recipe they hold, and keeps the best ones up to a fixed
length. It also attaches the reference-list entries that the kept text cites, so
that "grown as in Ref. [12]" can be resolved to a paper.

The cut is a filter, and a filter can lose things. How much it loses is measured,
not assumed: some papers are read in full as well, and the two readings compared.

    python -m kgr.passages          write _private/cache/passages/<arXiv>.txt
"""
from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Words that bring a stretch of text into consideration. Deliberately broad.
_WIDE = re.compile(
    r"grown|growth|flux|synthes|single[- ]crystal|crystals? (?:were|was)|ampoule|ampule|crucible"
    r"|centrifug|furnace|cooled|cooling|anneal|sealed|quartz tube|alumina|tantalum|sample preparation"
    r"|experimental (?:details|methods)|methods|EDX|EDS|energy[- ]dispersive",
    re.I,
)
# Signs that a stretch really is a recipe. Each one found adds to its score.
_STRONG = [
    re.compile(p, re.I)
    for p in (
        r"(?:were|was) (?:grown|synthesi[sz]ed|prepared)",
        r"self-?\s?flux|flux method|as (?:the )?flux",
        r"crucible|ampoule|ampule",
        r"centrifug",
        r"\d\s*(?:°|º|˚|K\b)\s*C?\s*(?:/|per\s*)\s*h|\d\s*°?\s*C\s*h\s*[−–-]\s*1",
        r"\d\s*(?:°|º|˚)\s*C\b|\d{3,4}\s*K\b",
        r"\d\s*(?:mm|mm2|mm3|mm²|mm³)\b",
        r"elsewhere|previously reported|as described in|following (?:the )?(?:procedure|method)",
        r"evacuated|sealed|argon|glove ?box",
    )
]
_REFERENCE = re.compile(r"\[(\d{1,3}(?:\s*[,–-]\s*\d{1,3})*)\]")
_REF_ENTRY = re.compile(r"(?m)^\s*\[(\d{1,3})\]\s+(.+)")

BEFORE, AFTER = 500, 900
MAX_CHARS = 7000
MAX_REFERENCE_CHARS = 300
MAX_REFERENCES = 8


@dataclass
class Passage:
    text: str
    n_windows: int
    best_score: int
    references_attached: int


def _windows(text: str) -> list[tuple[int, int]]:
    """Merge the stretches around every broad match into non-overlapping windows."""
    spans: list[list[int]] = []
    for match in _WIDE.finditer(text):
        start, end = max(0, match.start() - BEFORE), min(len(text), match.end() + AFTER)
        if spans and start <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    return [(start, end) for start, end in spans]


def _score(chunk: str) -> int:
    return sum(1 for pattern in _STRONG if pattern.search(chunk))


def _cited_numbers(chunk: str) -> list[int]:
    numbers: list[int] = []
    for match in _REFERENCE.finditer(chunk):
        for part in re.split(r"\s*,\s*", match.group(1)):
            bounds = re.split(r"\s*[–-]\s*", part)
            if len(bounds) == 2 and bounds[0].isdigit() and bounds[1].isdigit():
                low, high = int(bounds[0]), int(bounds[1])
                if 0 < high - low <= 10:
                    numbers.extend(range(low, high + 1))
            elif part.strip().isdigit():
                numbers.append(int(part))
    return list(dict.fromkeys(numbers))


def _reference_list(text: str) -> dict[int, str]:
    """Entries of the form "[12] Author, Journal ..." from the end of the paper.

    Only the last run of entries that starts at [1] is used, so that citations in
    the body ("[12] shows ...") are not mistaken for the list.
    """
    entries = list(_REF_ENTRY.finditer(text))
    starts = [i for i, entry in enumerate(entries) if entry.group(1) == "1"]
    if not starts:
        return {}
    found: dict[int, str] = {}
    for entry in entries[starts[-1]:]:
        number = int(entry.group(1))
        found.setdefault(number, " ".join(entry.group(2).split())[:MAX_REFERENCE_CHARS])
    return found


def cut(text: str) -> Passage:
    """The growth passage of one paper: best windows in reading order, then references."""
    windows = [(start, end, _score(text[start:end])) for start, end in _windows(text)]
    useful = [w for w in windows if w[2] >= 1]
    chosen: list[tuple[int, int, int]] = []
    total = 0
    for start, end, score in sorted(useful, key=lambda w: (-w[2], w[0])):
        length = end - start
        if total + length > MAX_CHARS:
            if total == 0:  # one very long window: keep its first part
                chosen.append((start, start + MAX_CHARS, score))
                total = MAX_CHARS
            continue
        chosen.append((start, end, score))
        total += length
    chosen.sort()
    pieces = [f"[offset {start}]\n{text[start:end].strip()}" for start, end, _ in chosen]
    body = "\n\n[...]\n\n".join(pieces)

    references = _reference_list(text)
    attached = []
    for number in _cited_numbers(body):
        if number in references and len(attached) < MAX_REFERENCES:
            attached.append(f"[{number}] {references[number]}")
    if attached:
        body += "\n\n[reference list entries cited above]\n" + "\n".join(attached)
    return Passage(body, len(chosen), max((w[2] for w in chosen), default=0), len(attached))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--texts", type=Path, default=ROOT / "_private" / "cache" / "text")
    parser.add_argument("--out", type=Path, default=ROOT / "_private" / "cache" / "passages")
    arguments = parser.parse_args(argv)
    arguments.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in sorted(arguments.texts.glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        passage = cut(text)
        (arguments.out / path.name).write_text(passage.text, encoding="utf-8")
        rows.append({
            "arxiv_id": path.stem, "text_chars": len(text), "passage_chars": len(passage.text),
            "n_windows": passage.n_windows, "best_score": passage.best_score,
            "references_attached": passage.references_attached,
        })
    with (arguments.out / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    empty = sum(1 for row in rows if row["n_windows"] == 0)
    print(f"{len(rows)} papers, {empty} with no window, "
          f"{sum(r['passage_chars'] for r in rows):,} characters kept of {sum(r['text_chars'] for r in rows):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
