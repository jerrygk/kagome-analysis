"""Each parser is tested on an answer saved from the real service."""

from conftest import KNOWN_DOIS

from kgr.normalise import title_key
from kgr.screen import compounds_named
from kgr.sources import arxiv, crossref, openalex, semanticscholar


def test_crossref_parses_known_papers(fixture_bytes):
    papers, total = crossref.parse(fixture_bytes("crossref_known.json"), query="q")
    by_doi = {p.doi: p for p in papers}
    assert set(KNOWN_DOIS.values()) <= set(by_doi)
    assert total >= 3

    ortiz = by_doi[KNOWN_DOIS["ortiz2020"]]
    assert ortiz.year == 2020
    assert ortiz.first_author == "Ortiz"
    assert ortiz.venue == "Physical Review Letters"
    assert "CsV3Sb5" in ortiz.title  # sub tags and TeX removed
    assert ortiz.sources == {"crossref"} and ortiz.queries == {"q"}
    assert ortiz.arxiv_id is None  # Crossref does not know the preprint


def test_crossref_skips_items_without_title_or_of_other_types():
    body = (
        b'{"message": {"total-results": 3, "items": ['
        b'{"DOI": "10.1/a", "type": "journal-article"},'
        b'{"DOI": "10.1/b", "type": "component", "title": ["A figure"]},'
        b'{"DOI": "10.1/c", "type": "journal-article", "title": ["Kept"]}]}}'
    )
    papers, total = crossref.parse(body)
    assert [p.doi for p in papers] == ["10.1/c"] and total == 3
    assert papers[0].year is None and papers[0].authors == []


def test_arxiv_parses_known_preprints(fixture_bytes):
    papers, total = arxiv.parse(fixture_bytes("arxiv_known.xml"), query="q")
    by_id = {p.arxiv_id: p for p in papers}
    assert {"2011.06745", "2309.13514"} <= set(by_id)
    assert total >= 2

    ortiz = by_id["2011.06745"]
    assert ortiz.doi == KNOWN_DOIS["ortiz2020"]  # the link to the journal version
    assert ortiz.first_author == "Ortiz"
    assert ortiz.year == 2020
    assert "CsV3Sb5" in ortiz.title
    assert ortiz.abstract


def test_arxiv_empty_answer():
    body = (
        b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" '
        b'xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
        b"<opensearch:totalResults>0</opensearch:totalResults></feed>"
    )
    assert arxiv.parse(body) == ([], 0)


def test_arxiv_licence_from_oai(fixture_bytes):
    licence = arxiv.parse_oai_licence(fixture_bytes("arxiv_oai_2011.06745.xml"))
    assert licence and licence.startswith("http")


def test_semanticscholar_parses_and_links_preprints(fixture_bytes):
    papers, total = semanticscholar.parse(fixture_bytes("semanticscholar_search.json"), query="q")
    assert papers and total >= len(papers)
    assert all(p.title for p in papers)
    assert any(p.doi and p.arxiv_id for p in papers)  # the link this source is for


def test_semanticscholar_drops_the_preprint_only_doi():
    body = (
        b'{"total": 1, "data": [{"title": "A preprint", "externalIds": '
        b'{"DOI": "10.48550/arXiv.2101.00001", "ArXiv": "2101.00001"}}]}'
    )
    (paper,), _ = semanticscholar.parse(body)
    assert paper.doi is None and paper.arxiv_id == "2101.00001"


def test_semanticscholar_handles_missing_fields():
    body = b'{"total": 2, "data": [{"title": null}, {"title": "T", "externalIds": null, "authors": null}]}'
    papers, total = semanticscholar.parse(body)
    assert len(papers) == 1 and total == 2
    assert papers[0].doi is None and papers[0].authors == []


def test_urls_carry_the_query():
    assert "query.bibliographic=CsV3Sb5" in crossref.build_url("CsV3Sb5", rows=5)
    assert "search_query=all%3ACsV3Sb5" in arxiv.build_url("all:CsV3Sb5")
    assert "query=CsCr3Sb5" in semanticscholar.build_url("CsCr3Sb5")
    assert arxiv.oai_url("2011.06745").endswith("metadataPrefix=arXiv")


def test_openalex_parses_citing_papers(fixture_bytes):
    papers, total = openalex.parse(fixture_bytes("openalex_cites.json"), query="q")
    assert total == 894
    by_doi = {p.doi: p for p in papers}
    ortiz = by_doi[KNOWN_DOIS["ortiz2020"]]
    assert ortiz.arxiv_id == "2011.06745"  # read from the list of locations
    assert ortiz.first_author == "Ortiz" and ortiz.year == 2020
    assert ortiz.venue == "Physical Review Letters"
    # OpenAlex spells the formula "Cs V 3 Sb 5". The screen and the title key
    # ignore spaces, so the paper is still recognised and still merges.
    assert "Cs V 3 Sb 5" in ortiz.title
    assert compounds_named(ortiz.title) == {"AV3Sb5"}
    journal, _ = crossref.parse(fixture_bytes("crossref_known.json"))
    crossref_title = next(p.title for p in journal if p.doi == KNOWN_DOIS["ortiz2020"])
    assert title_key(ortiz.title) == title_key(crossref_title)
    assert all(p.sources == {"openalex"} for p in papers)


def test_openalex_abstract_is_rebuilt_in_word_order():
    index = {"crystals": [2, 5], "Single": [0], "of": [3], "large": [1, 4]}
    assert openalex.abstract_text(index) == "Single large crystals of large crystals"
    assert openalex.abstract_text(None) is None and openalex.abstract_text({}) is None


def test_openalex_work_id_and_urls(fixture_bytes):
    work_id, cited_by = openalex.parse_work_id(fixture_bytes("openalex_work.json"))
    assert work_id == "W2974635060" and cited_by == 898
    url = openalex.build_cites_url(["W1", "W2"], page=3)
    assert "cites%3AW1%7CW2" in url and "&page=3&" in url and "cursor" not in url


def test_openalex_skips_untitled_and_other_types():
    body = b'{"meta": {"count": 2}, "results": [{"title": null, "type": "article"}, {"title": "A data set", "type": "dataset"}]}'
    assert openalex.parse(body) == ([], 2)


def test_openalex_arxiv_doi_becomes_an_arxiv_number():
    body = (
        b'{"meta": {"count": 1}, "results": [{"title": "A preprint", "type": "preprint", '
        b'"doi": "https://doi.org/10.48550/arxiv.2102.08356", "locations": []}]}'
    )
    (paper,), _ = openalex.parse(body)
    assert paper.doi is None and paper.arxiv_id == "2102.08356"
