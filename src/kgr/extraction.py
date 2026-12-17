"""Stage 2: hand the growth passages to a reader and check what comes back.

Why this module exists: the reading itself is done by a language model following
the fixed instructions in ``schema/EXTRACTION_PROMPT.md``. Everything around the
reading is ordinary code, kept here so that it can be tested: which papers go in
which batch, what a valid answer looks like, and how answers are gathered into one
table. A model's answer is never edited by hand; an answer that breaks a rule is
rejected and read again, and a value that parses but looks wrong is kept and
flagged by the checks of stage 3.

The output columns are the columns of the hand-labelling sheet, so that
``kgr.score`` can compare a model's reading with a person's reading unchanged.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from kgr.sample import LABEL_COLUMNS

# The sheet's columns, less the one only a person can fill, plus four more.
EXTRA_COLUMNS = ["recipe_cited_from_resolved", "size_basis", "outcome_reported", "failure_as_written"]
OUTPUT_COLUMNS = [c for c in LABEL_COLUMNS if c != "minutes_spent"] + EXTRA_COLUMNS

ALLOWED = {
    "has_growth_paragraph": {"yes", "no"},
    "recipe_origin": {"original", "cited", "modified_from_cited", "none"},
    "method": {"", "self_flux", "foreign_flux", "other"},
    "size_refers_to": {"", "as_grown_crystal", "measured_sample"},
    "size_basis": {"", "stated_maximum", "stated_typical", "measured_sample"},
    "outcome_reported": {"", "success", "partial", "failed", "not_reported"},
}
MAX_CELL = 160  # the instructions say 120; a little slack before an answer is rejected
MAX_NOTES = 200
SEPARATOR = "=== PAPER arXiv:{} ==="


def prompt_hash(path: Path) -> str:
    """SHA-256 of the instructions, recorded with every run."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_batches(ids: list[str], passages: Path, out: Path, prefix: str, max_chars: int = 55_000) -> list[Path]:
    """Write passages into batch files of at most ``max_chars`` characters each.

    Papers keep their order, and each starts with a separator line that carries its
    arXiv number, so the reader can name every answer.
    """
    out.mkdir(parents=True, exist_ok=True)
    batches: list[list[str]] = [[]]
    size = 0
    for arxiv_id in ids:
        text = (passages / f"{arxiv_id}.txt").read_text(encoding="utf-8")
        block = f"{SEPARATOR.format(arxiv_id)}\n{text}\n"
        if batches[-1] and size + len(block) > max_chars:
            batches.append([])
            size = 0
        batches[-1].append(block)
        size += len(block)
    paths = []
    for number, blocks in enumerate(batches, start=1):
        path = out / f"{prefix}_{number:02d}.txt"
        path.write_text("\n".join(blocks), encoding="utf-8")
        paths.append(path)
    return paths


def ids_in_batch(path: Path) -> list[str]:
    prefix = SEPARATOR.split("{")[0]
    return [line[len(prefix):].rstrip(" =") for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.startswith(prefix)]


def check_answer(line: str) -> tuple[dict | None, list[str]]:
    """Parse one line of a reader's answer and list every rule it breaks."""
    problems: list[str] = []
    try:
        answer = json.loads(line)
    except json.JSONDecodeError as error:
        return None, [f"not JSON: {error.msg}"]
    if not isinstance(answer, dict) or set(answer) != {"arxiv_id", "recipes"}:
        return None, ["keys must be exactly arxiv_id and recipes"]
    recipes = answer["recipes"]
    if not isinstance(recipes, list) or not recipes:
        return answer, ["recipes must be a non-empty list"]
    for number, recipe in enumerate(recipes, start=1):
        if not isinstance(recipe, dict):
            problems.append(f"recipe {number} is not an object")
            continue
        missing = [c for c in OUTPUT_COLUMNS if c not in recipe]
        extra = [k for k in recipe if k not in OUTPUT_COLUMNS]
        if missing:
            problems.append(f"recipe {number} lacks {', '.join(missing)}")
        if extra:
            problems.append(f"recipe {number} has unknown {', '.join(extra)}")
        for column, value in recipe.items():
            if not isinstance(value, str):
                problems.append(f"recipe {number}: {column} is not a string")
                continue
            limit = MAX_NOTES if column == "notes" else MAX_CELL
            if len(value) > limit:
                problems.append(f"recipe {number}: {column} longer than {limit} characters")
            if column in ALLOWED and value not in ALLOWED[column]:
                problems.append(f"recipe {number}: {column} = {value!r} is not allowed")
        if recipe.get("has_growth_paragraph") == "no":
            filled = [c for c in OUTPUT_COLUMNS
                      if c not in ("has_growth_paragraph", "recipe_origin", "notes", "where_in_paper") and recipe.get(c)]
            if recipe.get("recipe_origin") != "none" or filled:
                problems.append(f"recipe {number}: no growth paragraph, yet {', '.join(filled) or 'an origin'} is filled")
    return answer, problems


def check_file(path: Path, expected_ids: list[str]) -> tuple[list[dict], list[str]]:
    """Check a whole answer file against the papers its batch held."""
    answers, problems = [], []
    seen: list[str] = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        answer, found = check_answer(line)
        problems += [f"line {number}: {p}" for p in found]
        if answer and isinstance(answer, dict) and "arxiv_id" in answer:
            seen.append(str(answer["arxiv_id"]))
            answers.append(answer)
    missing = [i for i in expected_ids if i not in seen]
    unexpected = [i for i in seen if i not in expected_ids]
    duplicated = sorted({i for i in seen if seen.count(i) > 1})
    if missing:
        problems.append(f"no answer for {', '.join(missing)}")
    if unexpected:
        problems.append(f"answers for papers not in the batch: {', '.join(unexpected)}")
    if duplicated:
        problems.append(f"more than one answer for {', '.join(duplicated)}")
    return answers, problems


def no_passage_answer(arxiv_id: str) -> dict:
    """The answer recorded by rule, without reading, for a paper with no passage."""
    recipe = {column: "" for column in OUTPUT_COLUMNS}
    recipe.update(has_growth_paragraph="no", recipe_origin="none", notes="no passage found by kgr.passages")
    return {"arxiv_id": arxiv_id, "recipes": [recipe]}


def to_sheet(answers: list[dict], path: Path) -> None:
    """Write answers as a labelling sheet (one row per recipe) that kgr.score can read."""
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["order", "arxiv_id", "link", *LABEL_COLUMNS, *EXTRA_COLUMNS])
        for order, answer in enumerate(answers, start=1):
            for recipe in answer["recipes"]:
                cells = [recipe.get(c, "") for c in LABEL_COLUMNS]
                writer.writerow([order, f"arXiv:{answer['arxiv_id']}", f"https://arxiv.org/abs/{answer['arxiv_id']}",
                                 *cells, *[recipe.get(c, "") for c in EXTRA_COLUMNS]])
