import pytest

from kgr.models import Paper
from kgr.screen import compounds_named, screen


@pytest.mark.parametrize("text, family", [
    ("Superconductivity in the Z2 kagome metal KV3Sb5", "AV3Sb5"),
    ("Charge order in RbV$_3$Sb$_5$", "AV3Sb5"),
    ("CsV<sub>3</sub>Sb<sub>5</sub>: a topological kagome metal", "AV3Sb5"),
    ("Kagome superconductors AV3Sb5 (A = K, Rb, Cs)", "AV3Sb5"),
    ("Titanium doped kagome superconductor CsV3-xTixSb5", "AV3Sb5-doped"),
    ("Two domes in Cs(V1-xNbx)3Sb5", "AV3Sb5-doped"),
    ("Hole doping in CsV3Sb5-xSnx", "AV3Sb5-doped"),
    ("Superconductivity under pressure in CsCr₃Sb₅", "CsCr3Sb5"),
    ("Superconductivity and nematicity in CsTi3Bi5", "ATi3Bi5"),
])
def test_target_compounds_are_recognised(text, family):
    assert family in compounds_named(text)


@pytest.mark.parametrize("text", [
    "Flat bands in the kagome magnet FeSn",
    "Kagome spin ice HoAgGe",
    "ScV6Sn6: a bilayer kagome metal",
    "CsV3Sb4 does not exist",
    "",
    None,
])
def test_other_materials_are_not(text):
    assert compounds_named(text) == set()


def test_screen_reports_its_reasons():
    paper = Paper(
        title="A study of a kagome superconductor",
        abstract="Single crystals of CsV3Sb5 were grown by the self-flux method.",
    )
    verdict = screen(paper)
    assert verdict["candidate"] is True
    assert verdict["compound_in_title"] is False  # found in the abstract only
    assert verdict["compounds"] == ["AV3Sb5"]
    assert "flux" in verdict["growth_terms"] and "single crystal" in verdict["growth_terms"]


def test_screen_rejects_unrelated_paper():
    verdict = screen(Paper(title="Federated learning for 5G scheduling"))
    assert verdict["candidate"] is False and verdict["compounds"] == []


def test_screen_sees_chinese_and_japanese_growth_terms():
    zh = screen(Paper(title="笼目超导体 CsV3Sb5 单晶的助熔剂法生长"))
    ja = screen(Paper(title="カゴメ超伝導体 CsV3Sb5 の単結晶育成"))
    assert zh["candidate"] and "单晶" in zh["growth_terms"]
    assert ja["candidate"] and "単結晶" in ja["growth_terms"]
