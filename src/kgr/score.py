"""Compare extracted recipes with hand labels, field by field.

The hand labels are the reference ("gold"). A prediction is what an
extractor produced for the same paper in the same columns: the simple
patterns, or a language model. For every paper and every field, exactly one
of six things is true:

==============  ===========================================================
``both_empty``  neither gives a value: the paper does not state it
``match``       both give a value, and the values agree within the tolerance
``mismatch``    both give a value, and the values differ
``missed``      the label gives a value, the prediction gives none
``spurious``    the prediction gives a value, the label gives none
``adjudicate``  a filled cell could not be read by the unit rules
==============  ===========================================================

From the counts, for one field:

* **precision** = match / (match + mismatch + spurious): of the values the
  extractor gave, the share that are right;
* **recall** = match / (match + mismatch + missed): of the values that are in
  the papers, the share the extractor found and got right.

A mismatch lowers both, because a wrong value is at once a value that should
not have been given and a value that was not found. ``both_empty`` enters
neither, which matters here: most papers state no recipe, and counting every
empty cell as a success would make any extractor look accurate.

The tolerances and the treatment of empty and unreadable cells are read from
``schema/scoring_rules.json``. They were fixed before any label or model
output existed, so they cannot be tuned to flatter a result.
"""

from __future__ import annotations

import csv
import json
import re
from math import sqrt
from pathlib import Path

from .normalise import compact, norm_arxiv_id
from .units import (
    Quantity, clean, normalised_ratio, parse_cooling, parse_duration_h, parse_ratio,
    parse_size_mm, parse_temperature_c, slowest_rate,
)

OUTCOMES = ("both_empty", "match", "mismatch", "missed", "spurious", "adjudicate")
UNREADABLE = object()  # a filled cell that the rules cannot read

# Accepted spellings of each category, mapped to one canonical word.
_CATEGORIES: dict[str, dict[str, str]] = {
    "has_growth_paragraph": {"yes": "yes", "y": "yes", "true": "yes", "no": "no", "n": "no", "false": "no"},
    "recipe_origin": {
        "original": "original", "cited": "cited", "none": "none",
        "modified_from_cited": "modified_from_cited", "modified": "modified_from_cited",
    },
    "method": {
        "self_flux": "self_flux", "self-flux": "self_flux", "self flux": "self_flux", "selfflux": "self_flux",
        "foreign_flux": "foreign_flux", "foreign flux": "foreign_flux", "other": "other",
    },
    "crucible": {
        "alumina": "alumina", "al2o3": "alumina", "tantalum": "tantalum", "ta": "tantalum",
        "quartz": "quartz", "silica": "quartz", "graphite": "graphite", "carbon": "graphite",
    },
    "flux_removal": {
        "centrifuge": "centrifuge", "centrifuged": "centrifuge", "centrifuging": "centrifuge",
        "centrifugation": "centrifuge", "water": "water", "ethanol": "ethanol",
        "mechanical": "mechanical", "none": "none",
    },
    "size_refers_to": {
        "as_grown_crystal": "as_grown_crystal", "as grown crystal": "as_grown_crystal",
        "measured_sample": "measured_sample", "measured sample": "measured_sample",
    },
}

# Field name -> (kind, column of the sheet it is read from).
FIELDS: dict[str, tuple[str, str]] = {
    "has_growth_paragraph": ("category", "has_growth_paragraph"),
    "recipe_origin": ("category", "recipe_origin"),
    "compound_grown": ("formula", "compound_grown"),
    "method": ("category", "method"),
    "loading_ratio": ("ratio", "loading_ratio_as_written"),
    "crucible": ("category", "crucible"),
    "max_temperature": ("temperature", "max_temperature_as_written"),
    "hold_time": ("duration", "hold_time_as_written"),
    "slowest_cooling_rate": ("cooling_rate", "cooling_as_written"),
    "final_temperature": ("cooling_end", "cooling_as_written"),
    "flux_removal": ("category", "flux_removal"),
    "crystal_size": ("size", "crystal_size_as_written"),
    "size_refers_to": ("category", "size_refers_to"),
}


_POSTHOC: dict = {}


def series_formula(text: str) -> str:
    """A compound compared at the level of its series (post hoc rule of 13 December 2026).

    Added after the reference labels had been compared with the model's reading,
    hence reported beside the frozen rule and never in its place. It unifies minus
    signs, drops the list of compositions of a doped series ("(x = 0, 0.02, ...)",
    ", x = 0", "(Ln: Ce to Tm)") and treats "A and B" as "A, B" in any order. A
    family name still differs from one of its members, and a specific composition
    still differs from its general formula.
    """
    t = text.replace("\u2212", "-").replace("\u2013", "-")
    t = re.sub(r"\(\s*[A-Za-z]+\s*[=:][^)]*\)", "", t)
    t = re.sub(r",?\s*\b[xyz\u03b4]\s*=.*$", "", t)
    parts = [compact(part) for part in re.split(r"\s*(?:,|;|\band\b)\s*", t) if part.strip()]
    return ";".join(sorted(parts))


def load_rules(path: Path | None = None) -> dict:
    path = path or Path(__file__).resolve().parents[2] / "schema" / "scoring_rules.json"
    return json.loads(Path(path).read_text())


def read_sheet(path: Path) -> dict[str, dict]:
    """Read a labelling sheet into {arXiv number: row}.

    The arXiv number is taken from the ``link`` column, because a spreadsheet
    can damage a bare number such as 2510.20230. If a paper has more than one
    row (two recipes), the first is used and the paper is marked, so that a
    person looks at it.
    """
    rows: dict[str, dict] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            arxiv_id = norm_arxiv_id(row.get("link") or row.get("arxiv_id"))
            if not arxiv_id:
                continue
            if arxiv_id in rows:
                rows[arxiv_id]["_multi_recipe"] = True
                continue
            rows[arxiv_id] = dict(row)
    return rows


def _value(kind: str, field: str, row: dict):
    """The comparable value of one cell: None if empty, UNREADABLE if not parsed."""
    text = clean(row.get(FIELDS[field][1]))
    if not text:
        return None
    if kind == "category":
        return _CATEGORIES[field].get(text.lower().rstrip("."), UNREADABLE)
    if kind == "formula":
        return series_formula(text) if _POSTHOC.get("formula_series") else compact(text)
    if kind == "ratio":
        return normalised_ratio(parse_ratio(text)) or UNREADABLE
    if kind == "temperature":
        return parse_temperature_c(text) or UNREADABLE
    if kind == "duration":
        return parse_duration_h(text) or UNREADABLE
    if kind == "size":
        size = parse_size_mm(text)
        return size.largest if size else UNREADABLE
    # The two cooling fields are read from the same cell. A span with a
    # duration needs the starting temperature, taken from the maximum.
    start = parse_temperature_c(row.get("max_temperature_as_written"))
    steps = parse_cooling(text, start_c=start.high if start else None)
    if steps is None:
        return UNREADABLE
    if kind == "cooling_rate":
        rate = slowest_rate(steps)
        if rate is not None:
            return rate
        words = [step.qualitative for step in steps if step.qualitative]
        return words[0] if words else None
    ends = [step.end_c for step in steps if step.end_c is not None]
    return ends[-1] if ends else None


def _close(a: Quantity, b: Quantity, absolute: float = 0.0, relative: float = 0.0) -> bool:
    def near(x: float, y: float) -> bool:
        return abs(x - y) <= max(absolute, relative * max(abs(x), abs(y)))

    return a.is_range == b.is_range and near(a.low, b.low) and near(a.high, b.high)


def _agree(kind: str, gold, predicted, tolerances: dict) -> bool:
    if isinstance(gold, Quantity) != isinstance(predicted, Quantity):
        return False  # a number against a word such as "slowly"
    if kind == "temperature" or kind == "cooling_end":
        return _close(gold, predicted, absolute=tolerances["temperature_c_abs"])
    if kind == "duration":
        return _close(gold, predicted, relative=tolerances["duration_rel"])
    if kind == "cooling_rate" and isinstance(gold, Quantity):
        return _close(gold, predicted, relative=tolerances["rate_rel"])
    if kind == "size":
        return _close(gold, predicted, relative=tolerances["size_rel"])
    if kind == "ratio":
        return gold.keys() == predicted.keys() and all(
            abs(gold[s] - predicted[s]) <= tolerances["ratio_fraction_abs"] for s in gold
        )
    return gold == predicted


def compare_cell(field: str, gold_row: dict, predicted_row: dict, rules: dict) -> str:
    """Return one of OUTCOMES for one field of one paper."""
    kind = FIELDS[field][0]
    gold, predicted = _value(kind, field, gold_row), _value(kind, field, predicted_row)
    if gold is UNREADABLE or predicted is UNREADABLE:
        return "adjudicate"
    if gold is None and predicted is None:
        return "both_empty"
    if gold is None:
        return "spurious"
    if predicted is None:
        return "missed"
    return "match" if _agree(kind, gold, predicted, rules["tolerances"]) else "mismatch"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """The 95 % Wilson interval for k successes in n trials (None if n is 0)."""
    if n == 0:
        return None
    p = k / n
    centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def summarise(counts: dict[str, int]) -> dict:
    given = counts["match"] + counts["mismatch"] + counts["spurious"]
    present = counts["match"] + counts["mismatch"] + counts["missed"]
    return {
        **counts,
        "precision": counts["match"] / given if given else None,
        "precision_interval": wilson(counts["match"], given),
        "recall": counts["match"] / present if present else None,
        "recall_interval": wilson(counts["match"], present),
    }


def score(gold: dict[str, dict], predicted: dict[str, dict], strata: dict[str, str] | None = None,
          rules: dict | None = None) -> dict:
    """Score every labelled paper. A paper with no prediction row counts as all-empty.

    A row of the gold sheet counts as labelled once ``has_growth_paragraph`` is
    filled in, which the guide asks for on every paper. Rows not yet labelled
    are skipped and counted, so a half-finished sheet can be scored without
    its blank rows being read as "the paper states nothing".

    Returns the per-field summary for all papers and for each stratum, and the
    list of cells a person has to look at.
    """
    rules = rules or load_rules()
    _POSTHOC.clear()
    _POSTHOC.update(rules.get("post_hoc", {}))
    strata = strata or {}
    groups = ["all", *sorted(set(strata.values()))]
    counts = {g: {f: dict.fromkeys(OUTCOMES, 0) for f in FIELDS} for g in groups}
    to_adjudicate = []
    n_labelled = 0
    for arxiv_id, gold_row in gold.items():
        if not clean(gold_row.get("has_growth_paragraph")):
            continue
        n_labelled += 1
        predicted_row = predicted.get(arxiv_id, {})
        for field in FIELDS:
            outcome = compare_cell(field, gold_row, predicted_row, rules)
            for group in ("all", strata.get(arxiv_id)):
                if group in counts:
                    counts[group][field][outcome] += 1
            if outcome == "adjudicate":
                to_adjudicate.append({"arxiv_id": arxiv_id, "field": field, "reason": "unreadable value"})
        if gold_row.get("_multi_recipe") or predicted_row.get("_multi_recipe"):
            to_adjudicate.append({"arxiv_id": arxiv_id, "field": "*", "reason": "more than one recipe row"})
    return {
        "rules_version": rules["version"],
        "n_papers": n_labelled,
        "n_unlabelled": len(gold) - n_labelled,
        "fields": {g: {f: summarise(c) for f, c in by_field.items()} for g, by_field in counts.items()},
        "adjudicate": to_adjudicate,
    }


def read_key(path: Path) -> dict[str, str]:
    """Read {arXiv number: stratum} from the key written with the gold sample."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return {norm_arxiv_id(row["arxiv_id"]): row["stratum"] for row in csv.DictReader(handle)}


def report(result: dict) -> str:
    """A plain-text table of precision and recall per field, for every group."""
    lines = [f"papers scored: {result['n_papers']}   not yet labelled: {result['n_unlabelled']}   "
             f"rules version: {result['rules_version']}"]
    for group, fields in result["fields"].items():
        lines.append(f"\n{group}")
        lines.append(f"{'field':24}{'match':>6}{'mism':>6}{'miss':>6}{'spur':>6}{'adj':>5}  precision          recall")
        for field, s in fields.items():
            def show(value, interval):
                return "     -          " if value is None else f"{value:5.2f} [{interval[0]:.2f},{interval[1]:.2f}]"
            lines.append(f"{field:24}{s['match']:6}{s['mismatch']:6}{s['missed']:6}{s['spurious']:6}{s['adjudicate']:5}  "
                         f"{show(s['precision'], s['precision_interval'])}  {show(s['recall'], s['recall_interval'])}")
    if result["adjudicate"]:
        lines.append(f"\n{len(result['adjudicate'])} cells need a person to look: " +
                     ", ".join(f"{a['arxiv_id']}:{a['field']}" for a in result["adjudicate"][:20]))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Score one sheet against another:

        python -m kgr.score --gold _private/gold/gold_sheet.csv \\
            --predicted _private/gold/model_output/model_sheet.csv --key _private/gold/gold_key.csv
    """
    import argparse

    parser = argparse.ArgumentParser(description="Compare a predicted sheet with a hand-labelled sheet.")
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--predicted", type=Path, required=True)
    parser.add_argument("--key", type=Path, help="gold key with the stratum of each paper")
    arguments = parser.parse_args(argv)
    strata = read_key(arguments.key) if arguments.key else None
    print(report(score(read_sheet(arguments.gold), read_sheet(arguments.predicted), strata)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
