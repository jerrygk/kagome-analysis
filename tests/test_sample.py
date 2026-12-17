from kgr.sample import draw_gold_sample


def make_rows(n=60):
    rows = []
    for i in range(n):
        rows.append({
            "arxiv_id": f"21{i:02d}.{i:05d}",
            "status": "ok" if i % 10 else "download_failed",  # every tenth has no text
            "gives_rate": str(i % 4 == 1),
            "has_numeric_size": str(i % 7 == 2),
        })
    return rows


def test_same_seed_same_sample_different_seed_different_sample():
    rows = make_rows()
    first = [r["arxiv_id"] for r in draw_gold_sample(rows, 20, seed=1)]
    again = [r["arxiv_id"] for r in draw_gold_sample(list(reversed(rows)), 20, seed=1)]
    other = [r["arxiv_id"] for r in draw_gold_sample(rows, 20, seed=2)]
    assert first == again  # the order of the input table does not matter
    assert first != other


def test_two_equal_halves_interleaved_with_no_repeats():
    sample = draw_gold_sample(make_rows(), 20, seed=3)
    assert len(sample) == 20
    assert [r["stratum"] for r in sample] == ["random", "enriched"] * 10
    assert len({r["arxiv_id"] for r in sample}) == 20


def test_any_even_prefix_is_balanced():
    sample = draw_gold_sample(make_rows(), 20, seed=3)
    for k in (2, 8, 14):
        strata = [r["stratum"] for r in sample[:k]]
        assert strata.count("random") == strata.count("enriched")


def test_enriched_half_only_holds_papers_the_patterns_flagged():
    for row in draw_gold_sample(make_rows(), 20, seed=4):
        if row["stratum"] == "enriched":
            assert row["gives_rate"] == "True" or row["has_numeric_size"] == "True"


def test_papers_without_text_and_excluded_papers_are_never_drawn():
    rows = make_rows()
    exclude = {rows[1]["arxiv_id"], rows[2]["arxiv_id"]}
    sample = draw_gold_sample(rows, 40, seed=5, exclude=exclude)
    drawn = {r["arxiv_id"] for r in sample}
    assert not drawn & exclude
    assert all(r["status"] == "ok" for r in sample)


def test_small_pool_gives_what_it_can():
    rows = make_rows(8)
    sample = draw_gold_sample(rows, 30, seed=6)
    assert 0 < len(sample) <= 7  # seven rows have text
    assert len({r["arxiv_id"] for r in sample}) == len(sample)


def test_sheet_hides_the_stratum_and_the_key_holds_it(tmp_path):
    import csv

    from kgr import sample

    rows = make_rows()
    signals, papers = tmp_path / "signals.csv", tmp_path / "papers.csv"
    with signals.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with papers.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["arxiv_id", "title"])
        writer.writerows([r["arxiv_id"], f"Title of {r['arxiv_id']}"] for r in rows)
    sheet, key = tmp_path / "gold" / "sheet.csv", tmp_path / "gold" / "key.csv"
    excluded = rows[1]["arxiv_id"]
    args = ["--n", "10", "--seed", "7", "--signals", str(signals), "--papers", str(papers),
            "--exclude", excluded, "--sheet", str(sheet), "--key", str(key)]
    assert sample.main(args) == 0

    sheet_rows = list(csv.DictReader(sheet.open()))
    key_rows = list(csv.DictReader(key.open()))
    assert len(sheet_rows) == len(key_rows) == 10
    assert "stratum" not in sheet_rows[0] and "gives_rate" not in sheet_rows[0]
    assert all(r[c] == "" for r in sheet_rows for c in sample.LABEL_COLUMNS)  # blank for the labeller
    assert all(r["arxiv_id"].startswith("arXiv:") for r in sheet_rows)  # never a bare number
    assert sheet_rows[0]["link"] == "https://arxiv.org/abs/" + sheet_rows[0]["arxiv_id"].removeprefix("arXiv:")
    assert sheet_rows[0]["title"].startswith("Title of")
    assert [r["arxiv_id"] for r in sheet_rows] == [r["arxiv_id"] for r in key_rows]
    assert f"arXiv:{excluded}" not in {r["arxiv_id"] for r in sheet_rows}
    assert key_rows[0]["seed"] == "7" and key_rows[0]["excluded"] == excluded  # the draw is on record
    assert {r["stratum"] for r in key_rows} == {"random", "enriched"}

    # A second draw must not erase a sheet that may already hold labels.
    sheet.write_text(sheet.read_text() + "typed by hand\n")
    before = sheet.read_text()
    assert sample.main(args) == 1
    assert sheet.read_text() == before
