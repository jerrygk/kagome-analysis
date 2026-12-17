import pytest

from kgr.normalise import arxiv_id_from_doi, is_preprint_doi
from kgr.normalise import (
    compact, family_key, norm_arxiv_id, norm_doi, plain_body_text, plain_formulae, title_key,
)


@pytest.mark.parametrize("raw", [
    "10.1103/PhysRevLett.125.247002",
    "https://doi.org/10.1103/PhysRevLett.125.247002",
    "http://dx.doi.org/10.1103/physrevlett.125.247002",
    "doi: 10.1103/PHYSREVLETT.125.247002 ",
])
def test_doi_spellings_agree(raw):
    assert norm_doi(raw) == "10.1103/physrevlett.125.247002"


@pytest.mark.parametrize("raw", [None, "", "not a doi", "11.1000/xyz"])
def test_doi_rejects_non_dois(raw):
    assert norm_doi(raw) is None


@pytest.mark.parametrize("raw, expected", [
    ("2011.06745", "2011.06745"),
    ("arXiv:2011.06745v2", "2011.06745"),
    ("http://arxiv.org/abs/2309.13514v3", "2309.13514"),
    ("cond-mat/0501234v1", "cond-mat/0501234"),
    ("no number here", None),
    (None, None),
])
def test_arxiv_id(raw, expected):
    assert norm_arxiv_id(raw) == expected


@pytest.mark.parametrize("raw", [
    "CsV3Sb5",
    "CsV$_3$Sb$_5$",
    "CsV$_{3}$Sb$_{5}$",
    "CsV<sub>3</sub>Sb<sub>5</sub>",
    "CsV₃Sb₅",
    r"$\mathrm{CsV}_3\mathrm{Sb}_5$",
    '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML"><mml:mrow>\n <mml:mi>CsV</mml:mi>\n'
    " <mml:mn>3</mml:mn>\n <mml:mi>Sb</mml:mi> <mml:mn>5</mml:mn></mml:mrow></mml:math>",
])
def test_formula_typesettings_agree(raw):
    assert plain_formulae(raw) == "CsV3Sb5"


def test_compact_removes_spaces():
    assert compact("Cs V 3 Sb 5") == "csv3sb5"


def test_title_key_ignores_typesetting_case_and_punctuation():
    a = "CsV$_3$Sb$_5$: A Z$_2$ Topological Kagome Metal with a Superconducting Ground State"
    b = "CsV3Sb5: a Z2 topological kagome metal, with a superconducting ground state."
    assert title_key(a) == title_key(b)


def test_family_key():
    assert family_key("Ortiz") == family_key("ORTIZ") == "ortiz"
    assert family_key("Müller") == "muller"
    assert family_key(None) == ""


def test_inequality_signs_are_not_mistaken_for_tags():
    text = "Superconductivity for T < 5 K and pressure P > 4 GPa in CsCr<sub>3</sub>Sb<sub>5</sub>"
    assert plain_formulae(text) == "Superconductivity for T < 5 K and pressure P > 4 GPa in CsCr3Sb5"


def test_body_text_keeps_its_symbols():
    assert plain_body_text("cooled  at 2 °C/h\nfor T < 94 K, x_1 > 0") == "cooled at 2 °C/h for T < 94 K, x_1 > 0"


def test_preprint_dois_are_recognised():
    assert is_preprint_doi("10.48550/arxiv.2102.08356")
    assert is_preprint_doi("10.21203/rs.3.rs-690777/v1")
    assert not is_preprint_doi("10.1103/physrevlett.125.247002")
    assert not is_preprint_doi(None)
    assert arxiv_id_from_doi("10.48550/arxiv.2102.08356") == "2102.08356"
    assert arxiv_id_from_doi("10.1103/physrevlett.125.247002") is None
