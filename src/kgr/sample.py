"""Draw the sample of papers that is labelled by hand (the "gold" sample).

The accuracy of the recipe extractor in stage 2 is measured against labels
made by a person who has not seen the model's output. Which papers that
person reads has to be decided by a rule fixed in advance, or the choice
itself would bias the result.

The sample has two halves, because it has two jobs.

* **Random half.** Papers drawn at random from every preprint with text. This
  half answers "what share of papers carries a recipe of its own?", and only
  a random draw can answer that without bias.
* **Enriched half.** Papers drawn at random from those where the simple
  patterns saw a cooling rate or a crystal size. Most papers only cite a
  recipe, so a purely random sample of 30 would hold perhaps seven recipes,
  too few to measure accuracy field by field. This half supplies recipes.

The halves are interleaved (random, enriched, random, ...), so the first 2k
papers of the list are a balanced sample for any k, and the labeller can stop
early without spoiling the design. The draw is seeded, so anyone can
reproduce it from the signals table.

The labeller is not told which half a paper came from, because that would
reveal what the patterns found.
"""

from __future__ import annotations

import random


def _flag(row: dict, name: str) -> bool:
    return str(row.get(name, "")).strip().lower() == "true"


def draw_gold_sample(rows: list[dict], n: int, seed: int, exclude: set[str] = frozenset()) -> list[dict]:
    """Return `n` rows, each with a ``stratum`` of "random" or "enriched".

    `rows` are rows of the signals table. Papers without usable text, and
    papers whose arXiv number is in `exclude`, are never drawn.
    """
    rng = random.Random(seed)
    pool = sorted(
        (r for r in rows if r.get("status") == "ok" and r["arxiv_id"] not in exclude),
        key=lambda r: r["arxiv_id"],
    )
    n_random = (n + 1) // 2
    random_half = rng.sample(pool, min(n_random, len(pool)))
    taken = {r["arxiv_id"] for r in random_half}
    promising = [
        r for r in pool
        if r["arxiv_id"] not in taken and (_flag(r, "gives_rate") or _flag(r, "has_numeric_size"))
    ]
    enriched_half = rng.sample(promising, min(n - len(random_half), len(promising)))

    sample = []
    for i in range(max(len(random_half), len(enriched_half))):
        if i < len(random_half):
            sample.append({**random_half[i], "stratum": "random"})
        if i < len(enriched_half):
            sample.append({**enriched_half[i], "stratum": "enriched"})
    return sample


# The columns the labeller fills in, one row per paper. Values are entered as
# the paper writes them, with their units, so that reading and unit conversion
# can be checked separately when the labels are compared with a model.
LABEL_COLUMNS = [
    "has_growth_paragraph",  # yes / no
    "recipe_origin",  # original / cited / modified_from_cited / none
    "recipe_cited_from",  # reference numbers or DOIs the recipe is taken from
    "compound_grown",
    "method",  # self_flux / foreign_flux / other
    "flux_as_written",
    "loading_ratio_as_written",
    "crucible",
    "outer_container",
    "max_temperature_as_written",
    "hold_time_as_written",
    "cooling_as_written",  # e.g. "2 C/h to 600 C", "to 780 C over 300 h", "slowly"
    "flux_removal",
    "crystal_size_as_written",
    "size_refers_to",  # as_grown_crystal / measured_sample
    "where_in_paper",  # e.g. "Methods, 1st paragraph" or "Supplement S1"
    "minutes_spent",
    "notes",
]


def main(argv: list[str] | None = None) -> int:
    """Write the labelling sheet and, separately, the key that says which half."""
    import argparse
    import csv
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Draw the hand-labelled sample.")
    parser.add_argument("--n", type=int, default=30)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--signals", type=Path, default=Path("data/fulltext_signals.csv"))
    parser.add_argument("--papers", type=Path, default=Path("data/papers.csv"))
    parser.add_argument("--exclude", nargs="*", default=[], help="arXiv numbers never to draw")
    parser.add_argument("--sheet", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args(argv)

    with args.signals.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    with args.papers.open(encoding="utf-8") as handle:
        titles = {row["arxiv_id"]: row["title"] for row in csv.DictReader(handle) if row["arxiv_id"]}
    sample = draw_gold_sample(rows, args.n, args.seed, exclude=set(args.exclude))

    # The sheet is where the labels are typed. Drawing again must never erase
    # them, so an existing sheet or key stops the command.
    for existing in (args.sheet, args.key):
        if existing.exists():
            print(f"{existing} already exists; refusing to overwrite it. Choose another name.")
            return 1

    args.sheet.parent.mkdir(parents=True, exist_ok=True)
    with args.sheet.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["order", "arxiv_id", "link", "title", *LABEL_COLUMNS])
        for order, row in enumerate(sample, start=1):
            arxiv_id = row["arxiv_id"]
            link = f"https://arxiv.org/abs/{arxiv_id}"
            # "arXiv:" keeps a spreadsheet from reading 2510.20230 as a number
            # and saving it back as 2510.2023.
            writer.writerow([order, f"arXiv:{arxiv_id}", link, titles.get(arxiv_id, ""), *[""] * len(LABEL_COLUMNS)])
    with args.key.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["order", "arxiv_id", "stratum", "seed", "n_requested", "excluded"])
        for order, row in enumerate(sample, start=1):
            writer.writerow([order, f"arXiv:{row['arxiv_id']}", row["stratum"], args.seed, args.n,
                             " ".join(sorted(args.exclude))])
    print(f"{len(sample)} papers drawn with seed {args.seed}: sheet {args.sheet}, key {args.key}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
