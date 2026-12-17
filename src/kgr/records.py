"""Stage 3: turn the readers' answers into checked growth records and one table.

Why this module exists: a reader writes what the paper says, as the paper says it
("850-900 °C", "2-4 °C/h to 500-600 °C", "up to 3 x 2 x 0.1 mm3"). Analysis needs
numbers in one unit. This module parses every cell with ``kgr.units``, builds a
record in the format of ``schema/growth_record.schema.json``, validates it, and runs
rule checks that catch the ways a reading goes wrong (a temperature in kelvin read
as Celsius, micrometres read as millimetres, a measurement temperature taken for a
furnace temperature, a cited paper's programme filled in from memory).

Nothing a check finds is corrected. The record keeps the value it was given and the
name of every check it failed, so that a person can look, and so that the analysis
can leave flagged values out and say how many it left out.

    python -m kgr.records      read _private/extraction/answers.jsonl, write data/
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from kgr import units
from kgr.screen import compounds_named
from .journals import doi_of, is_journal_key, key_of

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_VERSION = "0.2"

_CATEGORY = {
    "crucible": {"alumina": "alumina", "al2o3": "alumina", "tantalum": "tantalum", "ta": "tantalum",
                 "quartz": "quartz", "silica": "quartz", "graphite": "graphite", "carbon": "graphite"},
    "flux_removal": {"centrifuge": "centrifuge", "centrifuged": "centrifuge", "centrifugation": "centrifuge",
                     "centrifuging": "centrifuge", "water": "water", "ethanol": "ethanol",
                     "mechanical": "mechanical", "mechanically": "mechanical", "none": "none"},
}

# The bounds of a plausible flux growth of these compounds. A value outside them is
# not removed, only flagged.
PLAUSIBLE = {
    "max_temperature_c": (300.0, 1250.0),  # 1273 K read as °C lands above it
    "rate_c_per_h": (0.1, 300.0),
    "size_mm": (0.005, 30.0),
    "hold_time_h": (0.1, 500.0),
}

TABLE_COLUMNS = [
    "record_id", "arxiv_id", "doi", "year", "first_author", "family", "compound", "recipe_origin",
    "cites_resolved", "method", "flux_as_written", "loading_ratio", "crucible", "outer_container",
    "max_temperature_c", "max_temperature_is_range", "hold_time_h", "cooling_as_written", "n_cooling_steps",
    "slowest_rate_c_per_h", "slowest_rate_low", "slowest_rate_high", "rate_is_derived", "final_temperature_c",
    "flux_removal", "size_as_written", "largest_size_mm", "size_bound", "size_refers_to", "size_basis",
    "outcome", "failure_as_written", "recipe_key", "checks_failed",
]


def _category(field: str, text: str) -> str | None:
    text = units.clean(text).lower().rstrip(".")
    if not text:
        return None
    if text in _CATEGORY[field]:
        return _CATEGORY[field][text]
    for word, value in _CATEGORY[field].items():
        if re.search(rf"\b{re.escape(word)}\b", text):
            return value
    return "other"


def family_of(compound: str) -> str:
    """The compound family of a formula as written, or "other"."""
    # "(K,Rb,Cs)V3Sb5" or "AV3Sb5(A=K,Rb,Cs)" name the whole family: read the A site as A.
    compound = re.sub(r"\([A-Za-z, ]+\)(?=(?:V3Sb5|Ti3Bi5|Cr3Sb5))", "A", compound)
    compound = re.sub(r"\(A\s*=[^)]*\)", "", compound)
    # "Cs(V0.86Ta0.14)3Sb5": a substituted V site is a doped crystal of the family.
    if re.search(r"\(V[^)]*\)3Sb5|\(Sb[^)]*\)5", compound):
        return "AV3Sb5-doped"
    named = compounds_named(compound)
    for family in ("AV3Sb5-doped", "CsCr3Sb5", "ATi3Bi5", "AV3Sb5"):
        if family in named:
            return family
    return "other"


def _fmt(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}"


def checks(recipe: dict, parsed: dict) -> list[str]:
    """Names of the rule checks a recipe fails."""
    failed = []
    for column, key in (("max_temperature_as_written", "max_t"), ("hold_time_as_written", "hold"),
                        ("cooling_as_written", "cooling"), ("crystal_size_as_written", "size"),
                        ("loading_ratio_as_written", "ratio")):
        if units.clean(recipe.get(column)) and parsed[key] is None:
            failed.append(f"unparsed_{key}")
    max_t, rate, size, hold = parsed["max_t"], parsed["rate"], parsed["size"], parsed["hold"]
    if max_t and not PLAUSIBLE["max_temperature_c"][0] <= max_t.mid <= PLAUSIBLE["max_temperature_c"][1]:
        failed.append("max_temperature_implausible")
    if rate and not PLAUSIBLE["rate_c_per_h"][0] <= rate.mid <= PLAUSIBLE["rate_c_per_h"][1]:
        failed.append("rate_implausible")
    if size and size.largest and not PLAUSIBLE["size_mm"][0] <= size.largest.mid <= PLAUSIBLE["size_mm"][1]:
        failed.append("size_implausible")
    if hold and not PLAUSIBLE["hold_time_h"][0] <= hold.mid <= PLAUSIBLE["hold_time_h"][1]:
        failed.append("hold_time_implausible")
    final = parsed["final_t"]
    if final is not None and max_t is not None and final.mid >= max_t.mid:
        failed.append("cooling_ends_above_maximum")
    programme_filled = any(units.clean(recipe.get(c)) for c in
                           ("max_temperature_as_written", "cooling_as_written", "loading_ratio_as_written"))
    if recipe.get("recipe_origin") == "cited" and programme_filled:
        failed.append("cited_but_programme_given")
    if parsed.get("slow_stage_without_rate"):
        failed.append("growth_rate_not_given")
    if size and recipe.get("crystal_size_as_written") and not recipe.get("size_refers_to"):
        failed.append("size_without_basis")
    # The reader's own notes saying it read through a misprint: the value may come from
    # the reader's knowledge rather than the page, which the instructions forbid.
    if re.search(r"garbled|typo|misprint|read (?:it )?as|probably|likely means|interpreted as",
                 recipe.get("notes", ""), re.I):
        failed.append("reader_interpreted_text")
    return failed


def parse(recipe: dict) -> dict:
    """Every number a recipe holds, parsed; None where a cell is empty or unreadable."""
    max_t = units.parse_temperature_c(recipe.get("max_temperature_as_written"))
    steps = units.parse_cooling(recipe.get("cooling_as_written"), start_c=max_t.mid if max_t else None)
    ends = [step.end_c for step in steps or [] if step.end_c is not None]
    return {
        "max_t": max_t,
        "hold": units.parse_duration_h(recipe.get("hold_time_as_written")),
        "cooling": steps,
        "rate": None if units.has_unquantified_slow_stage(recipe.get("cooling_as_written"))
                else units.slowest_rate(steps),
        "slow_stage_without_rate": units.has_unquantified_slow_stage(recipe.get("cooling_as_written")),
        "final_t": ends[-1] if ends else None,
        "size": units.parse_size_mm(recipe.get("crystal_size_as_written")),
        "ratio": units.parse_ratio(recipe.get("loading_ratio_as_written")),
    }


def recipe_key(family: str, method: str | None, parsed: dict) -> str:
    """Two records with the same key describe the same recipe."""
    ratio = units.normalised_ratio(parsed["ratio"])
    parts = [
        family, method or "",
        _fmt(parsed["max_t"].mid if parsed["max_t"] else None),
        _fmt(parsed["rate"].mid if parsed["rate"] else None),
        _fmt(parsed["final_t"].mid if parsed["final_t"] else None),
        ",".join(f"{k}{v:g}" for k, v in sorted(ratio.items())) if ratio else "",
    ]
    return "|".join(parts)


def build(answers: list[dict], papers: dict[str, dict], extracted_by: str = "model") -> tuple[list[dict], list[dict]]:
    """Records in the schema format, and the flat table rows, for every recipe with a growth paragraph."""
    records, rows = [], []
    for answer in answers:
        arxiv_id = answer["arxiv_id"]  # for a journal paper this is its key, doi_<DOI>
        journal = is_journal_key(arxiv_id)
        paper = papers.get(arxiv_id, {})
        for number, recipe in enumerate(answer["recipes"], start=1):
            if recipe.get("has_growth_paragraph") != "yes":
                continue
            parsed = parse(recipe)
            compound = re.sub(r"\s+", "", recipe.get("compound_grown", ""))
            family = family_of(compound) if compound else "other"
            method = recipe.get("method") or None
            failed = checks(recipe, parsed)
            cites = [c.strip() for c in re.split(r"\s;\s", recipe.get("recipe_cited_from_resolved", "")) if c.strip()]
            size = parsed["size"]
            status = recipe.get("outcome_reported") or "not_reported"
            record = {
                "record_id": (f"doi-{re.sub(r'[^a-z0-9.-]', '-', doi_of(arxiv_id).lower())}-r{number}" if journal
                              else f"arxiv-{arxiv_id}-r{number}"),
                "schema_version": SCHEMA_VERSION,
                "source": {
                    "kind": "paper" if journal else "preprint",
                    "doi": paper.get("doi") or (doi_of(arxiv_id) if journal else None),
                    "arxiv_id": None if journal else arxiv_id,
                    "version_read": "journal" if journal else "arXiv", "language": "en",
                    "licence": paper.get("licence") or None,
                    "locator": recipe.get("where_in_paper") or None, "lab_id": None,
                },
                "recipe_origin": {"kind": recipe.get("recipe_origin") if recipe.get("recipe_origin") != "none" else "unknown",
                                  "cites": cites},
                "target_compound": compound or "not stated",
                "family": family,
                "method": method,
                "loading": {"components": [], "flux_description": recipe.get("flux_as_written") or None,
                            "total_mass_g": None},
                "container": {"crucible": _category("crucible", recipe.get("crucible", "")),
                              "outer": recipe.get("outer_container") or None, "atmosphere": None},
                "programme": {
                    "max_temperature_c": parsed["max_t"].mid if parsed["max_t"] else None,
                    "hold_time_h": parsed["hold"].mid if parsed["hold"] else None,
                    "cooling_steps": [
                        {"from_c": None, "to_c": step.end_c.mid if step.end_c else None,
                         "rate_c_per_h": step.rate.mid if step.rate else None,
                         "rate_is_derived": step.rate_is_derived,
                         "rate_stated_as": step.qualitative}
                        for step in parsed["cooling"] or []
                    ],
                    "flux_removal": _category("flux_removal", recipe.get("flux_removal", "")),
                },
                "outcome": {
                    "status": status, "failure_mode": None, "phases_found": [],
                    "largest_dimension_mm": size.largest.mid if size and size.largest else None,
                    "dimensions_mm": list(size.dims_mm) if size else [],
                    "size_basis": {"stated_maximum": "stated_maximum", "stated_typical": "stated_typical"}.get(
                        recipe.get("size_basis", "")),
                    "size_refers_to": recipe.get("size_refers_to") or None,
                    "composition_at_percent": None, "composition_method": None,
                    "notes": recipe.get("failure_as_written") or None,
                },
                "extraction": {"by": extracted_by, "checks_failed": failed},
                "visibility": "public",
            }
            records.append(record)
            rate = parsed["rate"]
            rows.append({
                "record_id": record["record_id"], "arxiv_id": "" if journal else arxiv_id,
                "doi": paper.get("doi", "") or (doi_of(arxiv_id) if journal else ""),
                "year": paper.get("year", ""), "first_author": paper.get("first_author", ""),
                "family": family, "compound": compound, "recipe_origin": recipe.get("recipe_origin", ""),
                "cites_resolved": " ; ".join(cites), "method": method or "",
                "flux_as_written": recipe.get("flux_as_written", ""),
                "loading_ratio": ":".join(parsed["ratio"]) + " = " + ":".join(f"{v:g}" for v in parsed["ratio"].values())
                                 if parsed["ratio"] else "",
                "crucible": record["container"]["crucible"] or "", "outer_container": recipe.get("outer_container", ""),
                "max_temperature_c": _fmt(record["programme"]["max_temperature_c"]),
                "max_temperature_is_range": str(bool(parsed["max_t"] and parsed["max_t"].is_range)),
                "hold_time_h": _fmt(record["programme"]["hold_time_h"]),
                "cooling_as_written": recipe.get("cooling_as_written", ""),
                "n_cooling_steps": str(len(parsed["cooling"] or [])),
                "slowest_rate_c_per_h": _fmt(rate.mid if rate else None),
                "slowest_rate_low": _fmt(rate.low if rate else None),
                "slowest_rate_high": _fmt(rate.high if rate else None),
                "rate_is_derived": str(any(s.rate_is_derived for s in parsed["cooling"] or [])),
                "final_temperature_c": _fmt(parsed["final_t"].mid if parsed["final_t"] else None),
                "flux_removal": record["programme"]["flux_removal"] or "",
                "size_as_written": recipe.get("crystal_size_as_written", ""),
                "largest_size_mm": _fmt(record["outcome"]["largest_dimension_mm"]),
                "size_bound": size.bound if size else "",
                "size_refers_to": recipe.get("size_refers_to", ""), "size_basis": recipe.get("size_basis", ""),
                "outcome": status, "failure_as_written": recipe.get("failure_as_written", ""),
                "recipe_key": recipe_key(family, method, parsed), "checks_failed": ";".join(failed),
            })
    return records, rows


def paper_rows(answers: list[dict]) -> list[dict]:
    """One row per paper read: what kind of growth information it carries."""
    rows = []
    for answer in answers:
        first = answer["recipes"][0]
        origins = sorted({r.get("recipe_origin", "") for r in answer["recipes"]})
        rows.append({
            "arxiv_id": answer["arxiv_id"],
            "has_growth_paragraph": first.get("has_growth_paragraph", ""),
            "recipe_origins": ";".join(origins),
            "n_recipes": str(sum(1 for r in answer["recipes"] if r.get("has_growth_paragraph") == "yes")),
            "read_from": "no passage (rule)" if "no passage found" in first.get("notes", "") else "passage",
        })
    return rows


CITATION_COLUMNS = ["record_id", "arxiv_id", "compound", "recipe_origin", "cited_first_author", "cited_entry"]


def first_author(entry: str) -> str:
    """The surname of the first author of a shortened reference entry, or "" if none."""
    entry = re.sub(r"\(entry truncated\)|journal not shown", "", entry, flags=re.I).strip()
    if re.match(r"(?i)(see|supplement|supplementary|supplemental)\b", entry):
        return ""
    # "B. R. Ortiz, ..." or "Ortiz, Phys. Rev. ...": the last capitalised word
    # of more than one letter before the first comma is the surname.
    head = entry.split(",")[0]
    words = [w for w in re.findall(r"[A-Z][A-Za-z\'\-]+", head) if len(w) > 1]
    return words[-1] if words else ""


def citation_rows(rows: list[dict]) -> list[dict]:
    """One row per (record, cited reference): the recipe family tree, at first-author level."""
    out = []
    for row in rows:
        for entry in filter(None, (c.strip() for c in row["cites_resolved"].split(" ; "))):
            out.append({"record_id": row["record_id"], "arxiv_id": row["arxiv_id"], "compound": row["compound"],
                        "recipe_origin": row["recipe_origin"], "cited_first_author": first_author(entry),
                        "cited_entry": entry[:160]})
    return out


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--answers", type=Path, default=ROOT / "_private" / "extraction" / "answers.jsonl")
    parser.add_argument("--papers", type=Path, default=ROOT / "data" / "papers.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "data")
    parser.add_argument("--extra-answers", type=Path, nargs="*", default=[],
                        help="further answer files, such as the reading of open journal papers")
    arguments = parser.parse_args(argv)

    answers = []
    for path in [arguments.answers, *arguments.extra_answers]:
        answers += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with arguments.papers.open(newline="", encoding="utf-8") as handle:
        table = list(csv.DictReader(handle))
    papers = {row["arxiv_id"]: row for row in table if row["arxiv_id"]}
    papers.update({key_of(row["doi"]): row for row in table if row["doi"] and not row["arxiv_id"]})
    arguments.out.mkdir(parents=True, exist_ok=True)
    records, rows = build(answers, papers)

    try:
        import jsonschema
    except ImportError:  # validation is skipped, and said to be skipped
        jsonschema = None
    if jsonschema:
        schema = json.loads((ROOT / "schema" / "growth_record.schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        invalid = [(r["record_id"], e.message) for r in records for e in validator.iter_errors(r)]
        if invalid:
            for record_id, message in invalid[:20]:
                print(f"invalid {record_id}: {message}")
            raise SystemExit(f"{len(invalid)} schema errors")

    with (arguments.out / "growth_records.jsonl").open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_csv(arguments.out / "growth_records.csv", rows, TABLE_COLUMNS)
    write_csv(arguments.out / "recipe_citations.csv", citation_rows(rows), CITATION_COLUMNS)
    write_csv(arguments.out / "papers_read.csv", paper_rows(answers),
              ["arxiv_id", "has_growth_paragraph", "recipe_origins", "n_recipes", "read_from"])
    print(f"{len(answers)} papers, {len(records)} records, "
          f"{sum(1 for r in rows if r['checks_failed'])} with a failed check, "
          f"schema validation {'passed' if jsonschema else 'skipped (jsonschema not installed)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
