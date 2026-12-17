"""The SQL database must reproduce the numbers the Python pipeline reported,
and must refuse rows that cannot be right."""
import csv
import json
import sqlite3
from pathlib import Path

import pytest

from kgr import db

DATA = Path(__file__).resolve().parents[1] / "data"
PAPERS = DATA / "papers.csv"
SIGNALS = DATA / "fulltext_signals.csv"


@pytest.fixture(scope="module")
def connection():
    connection = db.build(PAPERS, SIGNALS)
    yield connection
    connection.close()


def one_row(connection, name):
    columns, rows = db.run_query(connection, name)
    assert len(rows) == 1
    return dict(zip(columns, rows[0]))


def test_routes_match_the_collector_summary(connection):
    summary = json.loads((DATA / "papers.summary.json").read_text())
    row = one_row(connection, "found_by_route")
    assert row["candidates"] == summary["candidates"]
    assert row["by_search"] == summary["candidates_found_by_search"]
    assert row["by_citation"] == summary["candidates_found_by_citation"]
    assert row["by_both"] == summary["candidates_found_by_both"]


def test_identifiers_match_the_collector_summary(connection):
    summary = json.loads((DATA / "papers.summary.json").read_text())
    row = one_row(connection, "identifiers")
    assert row["with_arxiv"] == summary["with_arxiv"]
    assert row["with_both"] == summary["with_doi_and_arxiv"]
    assert row["without_preprint"] == row["candidates"] - row["with_arxiv"]


def test_capture_recapture_is_chapmans_formula(connection):
    row = one_row(connection, "capture_recapture")
    expected = (row["n1"] + 1) * (row["n2"] + 1) / (row["m"] + 1) - 1
    assert row["estimated_total"] == pytest.approx(expected, abs=0.05)
    # the estimate can never be below the number of papers actually found
    assert row["estimated_total"] >= row["found"]


def test_signal_funnel_matches_a_count_made_without_sql(connection):
    with open(SIGNALS, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    def count(*columns):
        return sum(all(row[column] == "True" for column in columns) for row in rows)

    funnel = one_row(connection, "signal_funnel")
    assert funnel["preprints_with_text"] == len(rows)
    assert funnel["growth_paragraph"] == count("has_growth_paragraph")
    assert funnel["cites_recipe_elsewhere"] == count("cites_elsewhere")
    assert funnel["gives_rate"] == count("gives_rate")
    assert funnel["gives_size"] == count("has_numeric_size")
    assert funnel["gives_both"] == count("gives_rate", "has_numeric_size")


def test_running_total_ends_at_the_number_of_dated_papers(connection):
    _, rows = db.run_query(connection, "papers_per_year")
    dated = connection.execute("SELECT COUNT(*) FROM paper WHERE year IS NOT NULL").fetchone()[0]
    assert rows[-1][2] == dated
    assert [row[0] for row in rows] == sorted(row[0] for row in rows)


def test_licence_shares_add_up(connection):
    _, rows = db.run_query(connection, "licence_shares")
    with open(SIGNALS, newline="", encoding="utf-8") as handle:
        preprints = sum(1 for _ in csv.DictReader(handle))
    assert sum(row[1] for row in rows) == preprints
    assert sum(row[2] for row in rows) == pytest.approx(100.0, abs=0.5)


def test_gaps_are_reported_exactly(connection):
    with open(PAPERS, newline="", encoding="utf-8") as handle:
        gaps = {row["paper_id"] for row in csv.DictReader(handle) if not row["doi"] and not row["arxiv_id"]}
    _, rows = db.run_query(connection, "without_identifier")
    assert {row[0] for row in rows} == gaps


def test_every_named_query_runs(connection):
    for name in db.load_queries():
        columns, _ = db.run_query(connection, name)
        assert columns


def write_csv(path, header, row):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerow(row)


PAPER_HEADER = ["paper_id", "doi", "arxiv_id", "title", "year", "first_author", "n_authors",
                "venue", "licence", "sources", "compounds", "compound_in_title", "growth_terms"]
SIGNAL_HEADER = ["paper_id", "arxiv_id", "year", "compounds", "licence", "status", "text_chars",
                 "has_growth_paragraph", "cites_elsewhere", "gives_rate", "rates_per_h",
                 "max_temperature", "has_numeric_size", "largest_size_mm"]
GOOD_PAPER = ["doi:10.1/x", "10.1/x", "2101.00001", "A title", "2021", "Author", "3",
              "A journal", "", "crossref;arxiv", "AV3Sb5", "True", "flux"]
GOOD_SIGNAL = ["doi:10.1/x", "2101.00001", "2021", "AV3Sb5", "", "ok", "1000",
               "True", "False", "True", "100;2", "1000", "True", "2.0"]


def build_from(tmp_path, paper, signal):
    write_csv(tmp_path / "p.csv", PAPER_HEADER, paper)
    write_csv(tmp_path / "s.csv", SIGNAL_HEADER, signal)
    return db.build(tmp_path / "p.csv", tmp_path / "s.csv")


def test_a_valid_row_loads_and_lists_are_split(tmp_path):
    connection = build_from(tmp_path, GOOD_PAPER, GOOD_SIGNAL)
    assert connection.execute("SELECT COUNT(*) FROM paper_source").fetchone()[0] == 2
    assert connection.execute("SELECT MIN(rate_per_h) FROM signal_rate").fetchone()[0] == 2.0


@pytest.mark.parametrize(
    "column, value",
    [
        ("year", "1021"),             # a misread year
        ("n_authors", "-1"),
        ("sources", "crossref;guess"),  # a service that does not exist
        ("compounds", "CsV3Sb5"),      # a compound where a family name belongs
        ("title", ""),
    ],
)
def test_an_impossible_paper_is_refused(tmp_path, column, value):
    paper = list(GOOD_PAPER)
    paper[PAPER_HEADER.index(column)] = value
    with pytest.raises(sqlite3.IntegrityError):
        build_from(tmp_path, paper, GOOD_SIGNAL)


@pytest.mark.parametrize(
    "column, value",
    [
        ("largest_size_mm", "0"),          # a crystal of no size
        ("largest_size_mm", ""),           # flag says a size was read, but there is none
        ("has_growth_paragraph", "False"),  # see below: recipe cited elsewhere, yet no growth mention
        ("paper_id", "doi:10.1/unknown"),  # a signal for a paper that is not in the list
        ("rates_per_h", "2;-1"),
    ],
)
def test_an_impossible_signal_is_refused(tmp_path, column, value):
    signal = list(GOOD_SIGNAL)
    signal[SIGNAL_HEADER.index(column)] = value
    if column == "has_growth_paragraph":
        signal[SIGNAL_HEADER.index("cites_elsewhere")] = "True"  # cites elsewhere without a growth mention
    with pytest.raises(sqlite3.IntegrityError):
        build_from(tmp_path, GOOD_PAPER, signal)
