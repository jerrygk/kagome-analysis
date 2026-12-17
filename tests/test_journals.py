"""Open journal texts: keys, licences, and the two text converters, with no network."""
from kgr import journals, records

JATS = b"""<article><front/><body><sec><title>Methods</title>
<p>Single crystals were grown from a self flux <xref ref-type="bibr" rid="CR3">3</xref> and cooled at 2 \xc2\xb0C/h.</p>
</sec></body><back><ref-list><ref id="CR1"><label>1.</label><mixed-citation>Ortiz, B. R. et al. Phys. Rev. Mater. 3, 094407 (2019).</mixed-citation></ref>
<ref id="CR3"><label>3.</label><mixed-citation>Ortiz, B. R. et al. Phys. Rev. Lett. 125, 247002 (2020).</mixed-citation></ref></ref-list></back></article>"""

NATURE = """<html><div class="c-article-body"><section data-title="Methods"><h2>Methods</h2>
<p>Crystals were grown as in ref. <sup><a data-track="click" href="/articles/x#ref-CR12" id="r1">12</a></sup>.</p>
<script>var a = 1;</script></section></div>
<section aria-labelledby="Bib1"><ol><li><p class="c-article-references__text" id="ref-CR12">Ortiz, B. R. <i>et al.</i> 2019.</p></li></ol></section></html>"""


def test_keys_and_licences():
    assert journals.key_of("10.1038/S41467-023-39495-1") == "doi_10.1038_s41467-023-39495-1"
    assert journals.doi_of("doi_10.1038_s41467-023-39495-1") == "10.1038/s41467-023-39495-1"
    assert journals.is_journal_key("doi_10.1/x") and not journals.is_journal_key("2103.09188")
    assert journals.is_open_licence("https://creativecommons.org/licenses/by/4.0/")
    assert journals.is_open_licence("cc-by-nc") and not journals.is_open_licence("https://link.aps.org/licenses/aps-default-license")
    assert journals.researchsquare_pdf("10.21203/rs.3.rs-846651/v1") == "https://www.researchsquare.com/article/rs-846651/v1.pdf"
    assert journals.researchsquare_pdf("10.1038/x") is None


def test_jats_citations_and_reference_list():
    text = journals.jats_to_text(JATS)
    assert "self flux [3] and cooled at 2 °C/h" in text
    assert "[3] Ortiz, B. R. et al. Phys. Rev. Lett. 125, 247002 (2020)." in text


def test_nature_page_citations_and_reference_list():
    text = journals.nature_text(NATURE)
    assert "grown as in ref. [12]" in text
    assert "[12] Ortiz, B. R. et al. 2019." in text
    assert "var a" not in text


def test_journal_answer_builds_a_paper_record():
    recipe = {c: "" for c in records.TABLE_COLUMNS}
    answer = {"arxiv_id": "doi_10.1038_s41467-023-39495-1", "recipes": [{
        "has_growth_paragraph": "yes", "recipe_origin": "original", "compound_grown": "CsV3Sb5",
        "method": "self_flux", "max_temperature_as_written": "1000 °C", "cooling_as_written": "to 600 °C at 2 °C/h",
        "crystal_size_as_written": "up to 3 mm", "size_refers_to": "as_grown_crystal", "size_basis": "stated_maximum",
        "outcome_reported": "success"}]}
    built, rows = records.build([answer], {})
    assert built[0]["record_id"] == "doi-10.1038-s41467-023-39495-1-r1"
    assert built[0]["source"]["kind"] == "paper" and built[0]["source"]["arxiv_id"] is None
    assert rows[0]["arxiv_id"] == "" and rows[0]["doi"] == "10.1038/s41467-023-39495-1"
