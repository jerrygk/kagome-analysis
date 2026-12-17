"""Fetch the text of every candidate preprint and count signs of a recipe.

    python -m kgr.texts              # every candidate with an arXiv number
    python -m kgr.texts --limit 20   # the first 20 only

For each paper this reads the licence from arXiv, downloads the PDF, extracts
its text into the private cache, deletes the PDF, and runs the patterns of
`fulltext.recipe_signals` over the text. One row per paper goes to
``data/fulltext_signals.csv``: the licence and what the patterns saw. No paper
text is written to that table.

A run can be stopped and started again. A paper whose text is already in the
cache is not downloaded a second time.
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from .fulltext import pdf_to_text, recipe_signals
from .http import Fetcher, FetchError
from .sources import arxiv

COLUMNS = [
    "paper_id", "arxiv_id", "year", "compounds", "licence", "status", "text_chars",
    "has_growth_paragraph", "cites_elsewhere", "gives_rate",
    "rates_per_h", "max_temperature", "has_numeric_size", "largest_size_mm",
]


def text_path(text_dir: Path, arxiv_id: str) -> Path:
    return text_dir / (arxiv_id.replace("/", "_") + ".txt")


def fetch_text(arxiv_id: str, text_dir: Path, pdf_fetcher: Fetcher) -> str:
    """Return the text of a preprint, downloading it only if it is not cached.

    The PDF is kept just long enough to extract its text. Only the text stays
    on disk, which is a few per cent of the size of the PDF.
    """
    path = text_path(text_dir, arxiv_id)
    if path.exists():
        return path.read_text(encoding="utf-8")
    try:
        # arXiv asks programs to use its export mirror.
        pdf_bytes = pdf_fetcher.get(f"https://export.arxiv.org/pdf/{arxiv_id}", suffix=".pdf")
    except FetchError:
        # The mirror refuses some papers (large files answer "406"). The main
        # site serves them, and is asked at the same slow pace.
        pdf_bytes = pdf_fetcher.get(f"https://arxiv.org/pdf/{arxiv_id}", suffix=".pdf")
    with tempfile.TemporaryDirectory() as folder:
        pdf = Path(folder) / "paper.pdf"
        pdf.write_bytes(pdf_bytes)
        text = pdf_to_text(pdf)
    text_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def signals_row(row: dict, licence: str | None, text: str | None, status: str) -> dict:
    signals = recipe_signals(text or "")
    return {
        "paper_id": row["paper_id"],
        "arxiv_id": row["arxiv_id"],
        "year": row["year"],
        "compounds": row["compounds"],
        "licence": licence or "",
        "status": status,
        "text_chars": len(text or ""),
        "has_growth_paragraph": signals.has_growth_paragraph,
        "cites_elsewhere": signals.cites_elsewhere,
        "gives_rate": signals.gives_rate,
        "rates_per_h": ";".join(f"{v:g}" for v in signals.rates),
        "max_temperature": max(signals.temperatures, default=""),
        "has_numeric_size": signals.has_numeric_size,
        "largest_size_mm": max(signals.sizes_mm, default=""),
    }


def process(row: dict, text_dir: Path, meta_fetcher: Fetcher, pdf_fetcher: Fetcher) -> dict:
    """Licence, text and signals for one paper. A failure becomes a status."""
    arxiv_id = row["arxiv_id"]
    licence, text, status = None, None, "ok"
    try:
        licence = arxiv.parse_oai_licence(meta_fetcher.get(arxiv.oai_url(arxiv_id), suffix=".xml"))
    except (FetchError, ValueError, SyntaxError):
        status = "no_licence_record"
    try:
        text = fetch_text(arxiv_id, text_dir, pdf_fetcher)
    except FetchError:
        status = "download_failed"
    except (subprocess.CalledProcessError, OSError):
        status = "text_extraction_failed"
    if text is not None and len(text) < 2000:
        status = "text_too_short"  # a scanned PDF, or a withdrawn paper
    return signals_row(row, licence, text, status)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--papers", type=Path, default=Path("data/papers.csv"))
    parser.add_argument("--out", type=Path, default=Path("data/fulltext_signals.csv"))
    parser.add_argument("--cache", type=Path, default=Path("_private/cache"))
    args = parser.parse_args(argv)

    with args.papers.open(encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle) if row["arxiv_id"]]
    rows.sort(key=lambda row: row["arxiv_id"])
    if args.limit is not None:
        rows = rows[: args.limit]

    meta_fetcher = Fetcher(args.cache / "licence")  # small answers, kept
    pdf_fetcher = Fetcher(None)  # PDFs are not kept
    text_dir = args.cache / "text"
    results = []
    for number, row in enumerate(rows, start=1):
        result = process(row, text_dir, meta_fetcher, pdf_fetcher)
        results.append(result)
        if result["status"] != "ok" or number % 25 == 0 or number == len(rows):
            print(f"  {number}/{len(rows)} {result['arxiv_id']}: {result['status']}", flush=True)

    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    ok = sum(1 for r in results if r["status"] == "ok")
    print(f"{len(results)} preprints processed, {ok} with text, written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
