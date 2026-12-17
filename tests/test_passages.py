"""The cut of each paper to its growth passages."""
from kgr import passages

METHODS = (
    "Single crystals of CsV3Sb5 were grown by the self-flux method [12]. The mixture was sealed in an "
    "evacuated quartz ampoule, heated to 1000 °C and cooled at 2 °C/h to 650 °C. Crystals up to 3 mm were obtained."
)
FILLER = "The band structure shows a van Hove singularity near the M point. " * 60
REFERENCES = "\n[1] A. First, Journal 1, 1 (2020).\n[12] B. R. Ortiz, Phys. Rev. Mater. 3, 094407 (2019).\n"


def test_a_methods_paragraph_is_kept_and_its_reference_attached():
    cut = passages.cut(FILLER + METHODS + FILLER + REFERENCES)
    assert "cooled at 2 °C/h to 650 °C" in cut.text
    assert cut.best_score >= 5
    assert "[12] B. R. Ortiz" in cut.text and cut.references_attached == 1


def test_a_theory_paper_gives_no_passage():
    cut = passages.cut(FILLER * 3)
    assert cut.n_windows == 0 and cut.text == ""


def test_the_passage_is_capped():
    cut = passages.cut((METHODS + FILLER) * 40)
    assert len(cut.text) <= passages.MAX_CHARS + 2000  # windows plus markers and references


def test_cited_numbers_expand_ranges_and_lists():
    assert passages._cited_numbers("as in [3-5] and [9, 12]") == [3, 4, 5, 9, 12]
