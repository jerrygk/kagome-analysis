"""Stage 2: what a valid answer from a reader looks like."""
import json

from kgr import extraction


def recipe(**fields):
    base = {column: "" for column in extraction.OUTPUT_COLUMNS}
    base.update(has_growth_paragraph="yes", recipe_origin="original")
    base.update(fields)
    return base


def line(*recipes, arxiv_id="2101.00001"):
    return json.dumps({"arxiv_id": arxiv_id, "recipes": list(recipes)})


def test_a_valid_answer_passes():
    answer, problems = extraction.check_answer(line(recipe(max_temperature_as_written="1000 °C")))
    assert problems == [] and answer["arxiv_id"] == "2101.00001"


def test_each_broken_rule_is_named():
    assert extraction.check_answer("{not json")[1][0].startswith("not JSON")
    assert extraction.check_answer(json.dumps({"arxiv_id": "x"}))[1]
    missing = recipe(); missing.pop("crucible")
    assert any("lacks crucible" in p for p in extraction.check_answer(line(missing))[1])
    assert any("not allowed" in p for p in extraction.check_answer(line(recipe(recipe_origin="")))[1])
    assert any("longer than" in p for p in extraction.check_answer(line(recipe(flux_as_written="x" * 400)))[1])
    contradiction = recipe(has_growth_paragraph="no", recipe_origin="none", max_temperature_as_written="900 °C")
    assert any("no growth paragraph" in p for p in extraction.check_answer(line(contradiction))[1])


def test_a_file_must_answer_every_paper_once(tmp_path):
    path = tmp_path / "a.jsonl"
    path.write_text(line(recipe()) + "\n" + line(recipe()) + "\n" + line(recipe(), arxiv_id="9999.99999") + "\n")
    _, problems = extraction.check_file(path, ["2101.00001", "2101.00002"])
    joined = " | ".join(problems)
    assert "no answer for 2101.00002" in joined
    assert "not in the batch: 9999.99999" in joined
    assert "more than one answer for 2101.00001" in joined


def test_batches_keep_order_and_respect_the_size_limit(tmp_path):
    passages = tmp_path / "p"; passages.mkdir()
    ids = [f"2101.0000{k}" for k in range(5)]
    for i in ids:
        (passages / f"{i}.txt").write_text("x" * 300)
    paths = extraction.make_batches(ids, passages, tmp_path / "b", "t", max_chars=700)
    assert [i for p in paths for i in extraction.ids_in_batch(p)] == ids
    assert all(p.stat().st_size <= 700 + 50 for p in paths)


def test_the_rule_answer_for_no_passage_is_itself_valid():
    _, problems = extraction.check_answer(json.dumps(extraction.no_passage_answer("2101.00001")))
    assert problems == []
