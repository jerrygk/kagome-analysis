from conftest import KNOWN_DOIS

from kgr.merge import merge
from kgr.models import Paper
from kgr.sources import arxiv, crossref

LONG_TITLE = "Superconductivity under pressure in a chromium-based kagome metal"


def test_preprint_and_journal_version_become_one_record(fixture_bytes):
    """The key case, on real answers: arXiv 2011.06745 and its PRL version."""
    preprints, _ = arxiv.parse(fixture_bytes("arxiv_known.xml"))
    journal, _ = crossref.parse(fixture_bytes("crossref_known.json"))
    merged = merge(preprints + journal)

    ortiz = [p for p in merged if p.doi == KNOWN_DOIS["ortiz2020"]]
    assert len(ortiz) == 1
    assert ortiz[0].arxiv_id == "2011.06745"
    assert ortiz[0].sources == {"arxiv", "crossref"}
    assert ortiz[0].venue == "Physical Review Letters"  # journal record is the base

    # No DOI appears twice after merging.
    dois = [p.doi for p in merged if p.doi]
    assert len(dois) == len(set(dois))


def test_title_and_first_author_join_when_preprint_has_no_doi():
    preprint = Paper(title="Superconductivity under pressure in a chromium-based kagome metal",
                     authors=["Liu", "Cao"], arxiv_id="2309.13514", year=2023, sources={"arxiv"})
    journal = Paper(title="Superconductivity under pressure in a chromium-based kagome metal.",
                    authors=["Liu", "Cao"], doi=KNOWN_DOIS["liu2024"], year=2024, sources={"crossref"})
    merged = merge([preprint, journal])
    assert len(merged) == 1
    assert merged[0].doi == KNOWN_DOIS["liu2024"] and merged[0].arxiv_id == "2309.13514"
    assert merged[0].year == 2024  # the published year wins


def test_same_title_with_different_dois_stays_apart():
    """An erratum shares title and author with its parent but is another item."""
    paper = Paper(title=LONG_TITLE, authors=["Liu"], doi="10.1/original")
    erratum = Paper(title=LONG_TITLE, authors=["Liu"], doi="10.1/erratum")
    assert len(merge([paper, erratum])) == 2


def test_short_titles_are_never_joined_by_title():
    a = Paper(title="Kagome metals", authors=["Wang"], arxiv_id="2101.00001")
    b = Paper(title="Kagome metals", authors=["Wang"], arxiv_id="2202.00002")
    assert len(merge([a, b])) == 2


def test_same_title_different_first_author_stays_apart():
    a = Paper(title=LONG_TITLE, authors=["Liu"], arxiv_id="2101.00001")
    b = Paper(title=LONG_TITLE, authors=["Chen"], arxiv_id="2202.00002")
    assert len(merge([a, b])) == 2


def test_joining_is_transitive():
    """A~B by DOI and B~C by arXiv number put A and C in one record."""
    a = Paper(title="Version of record", doi="10.1/x", sources={"crossref"})
    b = Paper(title="Indexed copy", doi="10.1/x", arxiv_id="2101.00001", sources={"semanticscholar"})
    c = Paper(title="Preprint", arxiv_id="2101.00001", sources={"arxiv"})
    merged = merge([a, c, b])
    assert len(merged) == 1
    assert merged[0].sources == {"crossref", "semanticscholar", "arxiv"}


def test_merge_keeps_queries_and_fills_gaps():
    a = Paper(title=LONG_TITLE, authors=["Liu"], doi="10.1/x", queries={"q1"})
    b = Paper(title=LONG_TITLE, authors=["Liu"], doi="10.1/x", licence="https://l", queries={"q2"})
    (only,) = merge([a, b])
    assert only.queries == {"q1", "q2"} and only.licence == "https://l"


def test_merge_of_nothing():
    assert merge([]) == []


LONGER = "Spectroscopic evidence for a three-dimensional charge density wave in a kagome superconductor"


def test_research_square_preprint_joins_its_journal_version():
    """Same title and first author; the preprint has a DOI of its own."""
    preprint = Paper(title=LONGER, authors=["Li"], doi="10.21203/rs.3.rs-1167793/v1", sources={"openalex"})
    journal = Paper(title=LONGER, authors=["Li"], doi="10.1103/physrevresearch.4.033072",
                    arxiv_id="2112.06565", sources={"crossref"})
    for order in ([preprint, journal], [journal, preprint]):
        (only,) = merge(order)
        assert only.doi == "10.1103/physrevresearch.4.033072"  # the journal DOI is kept
        assert only.arxiv_id == "2112.06565"


def test_preprint_with_reordered_authors_joins_by_long_title():
    preprint = Paper(title=LONGER, authors=["Zhou"], doi="10.21203/rs.3.rs-690777/v1")
    journal = Paper(title=LONGER, authors=["Luo"], doi="10.1038/s41467-021-27946-6")
    (only,) = merge([preprint, journal])
    assert only.doi == "10.1038/s41467-021-27946-6"


def test_long_title_rule_needs_a_preprint_doi():
    """Two journal records with one title and different first authors stay apart."""
    a = Paper(title=LONGER, authors=["Zhou"], doi="10.1/a")
    b = Paper(title=LONGER, authors=["Luo"], doi="10.1/b")
    c = Paper(title=LONGER, authors=["Wang"])
    assert len(merge([a, b])) == 2
    assert len(merge([a, c])) == 2


def test_preprint_does_not_bridge_two_different_journal_papers():
    preprint = Paper(title=LONGER, authors=["Zhou"], doi="10.21203/rs.3.rs-1/v1")
    paper = Paper(title=LONGER, authors=["Luo"], doi="10.1/paper")
    erratum = Paper(title=LONGER, authors=["Luo"], doi="10.1/erratum")
    assert len(merge([preprint, paper, erratum])) == 3


def test_only_preprint_dois_keeps_one():
    a = Paper(title=LONGER, authors=["Li"], doi="10.21203/rs.3.rs-1/v1")
    b = Paper(title=LONGER, authors=["Li"], arxiv_id="2101.00001")
    (only,) = merge([a, b])
    assert only.doi == "10.21203/rs.3.rs-1/v1" and only.arxiv_id == "2101.00001"


def test_a_record_without_journal_doi_cannot_bridge_paper_and_erratum():
    """Whatever the order, a preprint must not pull two publications together."""
    preprint = Paper(title=LONGER, authors=["Luo"], arxiv_id="2101.00001")
    paper = Paper(title=LONGER, authors=["Luo"], doi="10.1/paper")
    erratum = Paper(title=LONGER, authors=["Luo"], doi="10.1/erratum")
    for order in ([preprint, paper, erratum], [paper, preprint, erratum], [paper, erratum, preprint]):
        merged = merge(order)
        assert len(merged) == 3, [p.paper_id for p in merged]
