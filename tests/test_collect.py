"""Stage 1 end to end, with the saved answers standing in for the network."""

import csv
import json
import os

import pytest
from conftest import FIXTURES, KNOWN_DOIS

from kgr import collect
from kgr.http import Fetcher, FetchError


class SavedAnswers:
    """Serve one saved answer per service, whatever the query."""

    FILES = {
        "api.crossref.org": "crossref_known.json",
        "export.arxiv.org": "arxiv_known.xml",
        "api.semanticscholar.org": "semanticscholar_search.json",
        "api.openalex.org/works/doi": "openalex_work.json",
    }
    n_network = n_cached = 0
    citing_total = 3  # as many as one page of the fixture holds

    def __init__(self):
        self.urls = []

    def get(self, url, suffix=".bin"):
        self.urls.append(url)
        if "api.openalex.org/works?" in url:
            page = json.loads((FIXTURES / "openalex_cites.json").read_text())
            page["meta"]["count"] = self.citing_total
            return json.dumps(page).encode()
        for host, name in self.FILES.items():
            if host in url:
                return (FIXTURES / name).read_bytes()
        raise FetchError(url)


def run(tmp_path, monkeypatch, *extra):
    monkeypatch.setattr(collect, "Fetcher", lambda cache: SavedAnswers())
    out = tmp_path / "papers.csv"
    args = ["--rows", "5", "--pages", "1", "--out", str(out), "--cache", str(tmp_path / "c"), *extra]
    assert collect.main(args) == 0
    with out.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle)), out


def test_known_papers_come_through_as_one_row_each(tmp_path, monkeypatch):
    """The anchor papers survive merging and screening, each as exactly one row.

    This tests the pipeline, not the queries: the saved answers were fetched
    by identifier, so a badly chosen query cannot make this test fail. Whether
    the live searches find the anchors is checked in notebook 01, section 4.
    """
    rows, _ = run(tmp_path, monkeypatch)
    dois = [row["doi"] for row in rows]
    for doi in KNOWN_DOIS.values():
        assert dois.count(doi) == 1, doi


def test_preprint_is_attached_to_its_journal_row(tmp_path, monkeypatch):
    rows, _ = run(tmp_path, monkeypatch)
    ortiz = next(r for r in rows if r["doi"] == KNOWN_DOIS["ortiz2020"])
    assert ortiz["arxiv_id"] == "2011.06745"
    assert "arxiv" in ortiz["sources"] and "crossref" in ortiz["sources"]
    assert ortiz["compounds"] == "AV3Sb5"


def test_table_holds_no_abstracts(tmp_path, monkeypatch):
    rows, out = run(tmp_path, monkeypatch)
    assert "abstract" not in rows[0]
    assert set(rows[0]) == set(collect.COLUMNS)
    assert out.with_suffix(".summary.json").exists()


def test_every_row_names_a_target_compound(tmp_path, monkeypatch):
    rows, _ = run(tmp_path, monkeypatch)
    assert rows and all(row["compounds"] for row in rows)


def test_a_failing_service_does_not_stop_the_run():
    class Down:
        def get(self, url, suffix=".bin"):
            raise FetchError("down")

    hits, report = collect.search_all(Down(), rows=5, log=lambda line: None)
    assert hits == [] and all(entry["failed"] for entry in report)
    hits, report = collect.chase_citations(Down(), log=lambda line: None)
    assert hits == [] and report == []


def test_every_page_is_fetched_up_to_the_total(monkeypatch):
    """A query with 7 results and 3 per page needs offsets 0, 3 and 6."""

    class Service:
        @staticmethod
        def build_url(query, rows, offset=0):
            return f"https://x.org/?q={query}&offset={offset}"

        @staticmethod
        def parse(body, query=""):
            offset = int(body)
            titles = [f"Paper number {i} about CsV3Sb5 crystals" for i in range(offset, min(offset + 3, 7))]
            return [collect.Paper(title=t) for t in titles], 7

    class Echo:
        def __init__(self):
            self.offsets = []

        def get(self, url, suffix=".bin"):
            self.offsets.append(int(url.rsplit("=", 1)[1]))
            return str(self.offsets[-1]).encode()

    monkeypatch.setattr(collect, "SERVICES", {"arxiv": Service})
    monkeypatch.setattr(collect, "QUERIES", {"arxiv": ["q"]})
    fetcher = Echo()
    hits, report = collect.search_all(fetcher, rows=3, log=lambda line: None)
    assert fetcher.offsets == [0, 3, 6]
    assert len(hits) == 7 and report[0]["fetched"] == 7 and report[0]["total"] == 7

    limited = Echo()
    hits, _ = collect.search_all(limited, rows=3, pages=1, log=lambda line: None)
    assert limited.offsets == [0] and len(hits) == 3


def test_relevance_ranked_services_stop_at_their_cap(monkeypatch):
    class Endless:
        @staticmethod
        def build_url(query, rows, offset=0):
            return f"https://x.org/?offset={offset}"

        @staticmethod
        def parse(body, query=""):
            return [collect.Paper(title="A hit")] * 100, 1_000_000

    class Count:
        calls = 0

        def get(self, url, suffix=".bin"):
            Count.calls += 1
            return b""

    monkeypatch.setattr(collect, "SERVICES", {"crossref": Endless})
    monkeypatch.setattr(collect, "QUERIES", {"crossref": ["q"]})
    collect.search_all(Count(), rows=100, log=lambda line: None)
    assert Count.calls == 2  # 200 results, the cap for Crossref


def test_citation_chasing_fetches_every_page():
    fetcher = SavedAnswers()
    fetcher.citing_total = 450  # three pages of 200
    hits, report = collect.chase_citations(fetcher, anchor_dois=["10.1/a", "10.1/b"], log=lambda line: None)
    cites_urls = [u for u in fetcher.urls if "works?" in u]
    assert [u.split("page=")[2].split("&")[0] for u in cites_urls] == ["1", "2", "3"]
    assert "W2974635060%7CW2974635060" in cites_urls[0]  # both anchors, joined by "|"
    assert all("openalex" in p.sources for p in hits)
    assert report[-1]["fetched"] == 9 and report[-1]["total"] == 450 and not report[-1]["failed"]


def test_citation_found_papers_reach_the_table(tmp_path, monkeypatch):
    rows, out = run(tmp_path, monkeypatch)
    summary = json.loads(out.with_suffix(".summary.json").read_text())
    assert summary["candidates_found_by_citation"] >= 1
    assert summary["raw_hits_citation"] == 3
    assert summary["screened_out_on_title_alone"] >= summary["screened_out_on_title_alone_citing_an_anchor"] >= 0
    ortiz = next(r for r in rows if r["doi"] == KNOWN_DOIS["ortiz2020"])
    assert "openalex" in ortiz["sources"]  # found by search and by citation, one row

    without, out = run(tmp_path, monkeypatch, "--no-citations")
    summary = json.loads(out.with_suffix(".summary.json").read_text())
    assert summary["raw_hits_citation"] == 0 and summary["candidates_found_by_citation"] == 0


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("KGR_LIVE") != "1", reason="set KGR_LIVE=1 to talk to arXiv")
def test_live_arxiv_still_answers_in_the_same_format(tmp_path):
    from kgr.sources import arxiv

    body = Fetcher(tmp_path).get(arxiv.build_url("all:CsCr3Sb5", rows=2))
    papers, total = arxiv.parse(body)
    assert total > 0 and papers and papers[0].arxiv_id
