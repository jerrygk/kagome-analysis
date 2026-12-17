"""The scorer, on small sheets written for these tests."""

import csv

import pytest

from kgr import score as sc
from kgr.sample import LABEL_COLUMNS

RULES = sc.load_rules()

GOLD = {
    "has_growth_paragraph": "yes", "recipe_origin": "original", "compound_grown": "CsV3Sb5",
    "method": "self_flux", "loading_ratio_as_written": "Cs:V:Sb = 7:3:14", "crucible": "alumina",
    "max_temperature_as_written": "1000 °C", "hold_time_as_written": "24 h",
    "cooling_as_written": "to 900 °C at 100 °C/h, then to 500 °C at 2 °C/h",
    "flux_removal": "water", "crystal_size_as_written": "up to 3 × 2 × 0.1 mm3",
    "size_refers_to": "as_grown_crystal",
}


def outcomes(gold, predicted):
    return {field: sc.compare_cell(field, gold, predicted, RULES) for field in sc.FIELDS}


def test_identical_rows_match_on_every_field():
    assert set(outcomes(GOLD, GOLD).values()) == {"match"}


def test_same_facts_in_other_units_and_spellings_still_match():
    predicted = {
        **GOLD,
        "compound_grown": "CsV$_3$Sb$_5$",
        "method": "self-flux",
        "loading_ratio_as_written": "Cs:V:Sb = 14:6:28",  # the same proportions
        "crucible": "Al2O3",
        "max_temperature_as_written": "1273 K",  # 999.85 °C, inside the 5 °C tolerance
        "hold_time_as_written": "1 day",
        "cooling_as_written": "100 K/h to 1173 K; then 2 K/h to 773 K",
        "crystal_size_as_written": "up to 3 mm",
    }
    assert set(outcomes(GOLD, predicted).values()) == {"match"}


@pytest.mark.parametrize("column, value, field", [
    ("max_temperature_as_written", "1050 °C", "max_temperature"),
    ("hold_time_as_written", "20 h", "hold_time"),
    ("cooling_as_written", "to 900 °C at 100 °C/h, then to 500 °C at 3 °C/h", "slowest_cooling_rate"),
    ("cooling_as_written", "to 900 °C at 100 °C/h, then to 600 °C at 2 °C/h", "final_temperature"),
    ("crystal_size_as_written", "up to 5 mm", "crystal_size"),
    ("crucible", "tantalum", "crucible"),
    ("recipe_origin", "cited", "recipe_origin"),
    ("loading_ratio_as_written", "Cs:V:Sb = 1:3:5", "loading_ratio"),
    ("compound_grown", "KV3Sb5", "compound_grown"),
])
def test_a_wrong_value_is_a_mismatch_on_that_field_only(column, value, field):
    result = outcomes(GOLD, {**GOLD, column: value})
    assert result[field] == "mismatch"
    assert [f for f, o in result.items() if o != "match"] == [field]


def test_kelvin_read_as_celsius_is_caught():
    """A model that copies "1273" and calls it °C is 273 degrees out."""
    assert outcomes(GOLD, {**GOLD, "max_temperature_as_written": "1273 °C"})["max_temperature"] == "mismatch"


def test_microns_read_as_millimetres_is_caught():
    gold = {**GOLD, "crystal_size_as_written": "800 × 250 × 10 μm3"}
    assert outcomes(gold, {**gold, "crystal_size_as_written": "800 × 250 × 10 mm3"})["crystal_size"] == "mismatch"


def test_missed_spurious_and_both_empty():
    gold = {**GOLD, "flux_removal": "", "crystal_size_as_written": ""}
    predicted = {**GOLD, "flux_removal": "centrifuge", "crystal_size_as_written": "", "hold_time_as_written": ""}
    result = outcomes(gold, predicted)
    assert result["flux_removal"] == "spurious"  # given, but not in the paper
    assert result["crystal_size"] == "both_empty"
    assert result["hold_time"] == "missed"


def test_unreadable_cells_go_to_a_person_and_are_never_wrong():
    assert outcomes(GOLD, {**GOLD, "max_temperature_as_written": "very hot"})["max_temperature"] == "adjudicate"
    assert outcomes({**GOLD, "crucible": "a boat"}, GOLD)["crucible"] == "adjudicate"
    assert outcomes({**GOLD, "loading_ratio_as_written": "1:3:14:10"}, GOLD)["loading_ratio"] == "adjudicate"


def test_a_range_does_not_match_a_single_value():
    gold = {**GOLD, "max_temperature_as_written": "850-900 °C"}
    assert outcomes(gold, {**gold})["max_temperature"] == "match"
    assert outcomes(gold, {**gold, "max_temperature_as_written": "900 °C"})["max_temperature"] == "mismatch"


def test_slowly_matches_slowly_and_not_a_number():
    gold = {**GOLD, "cooling_as_written": "cooled down to 763 K slowly"}
    assert outcomes(gold, gold)["slowest_cooling_rate"] == "match"
    predicted = {**gold, "cooling_as_written": "2 K/h to 763 K"}
    result = outcomes(gold, predicted)
    assert result["slowest_cooling_rate"] == "mismatch" and result["final_temperature"] == "match"


def test_rate_derived_from_a_span_uses_the_maximum_temperature():
    gold = {**GOLD, "max_temperature_as_written": "1150 °C", "cooling_as_written": "to 780 °C over 300 h"}
    predicted = {**gold, "cooling_as_written": "1.23 °C/h to 780 °C"}
    assert outcomes(gold, predicted)["slowest_cooling_rate"] == "match"


def test_precision_and_recall_count_what_they_should():
    counts = {"both_empty": 10, "match": 6, "mismatch": 2, "missed": 1, "spurious": 3, "adjudicate": 1}
    summary = sc.summarise(counts)
    assert summary["precision"] == pytest.approx(6 / 11)  # 6 right of 11 given
    assert summary["recall"] == pytest.approx(6 / 9)  # 6 right of 9 in the papers
    low, high = summary["recall_interval"]
    assert low < 6 / 9 < high
    nothing = sc.summarise(dict.fromkeys(sc.OUTCOMES, 0))
    assert nothing["precision"] is None and nothing["precision_interval"] is None


def test_wilson_interval_known_values():
    low, high = sc.wilson(3, 12)
    assert low == pytest.approx(0.089, abs=0.002) and high == pytest.approx(0.532, abs=0.002)
    assert sc.wilson(0, 0) is None
    low, high = sc.wilson(10, 10)
    assert high == 1.0 and low > 0.7  # never above 1, and not "certain" either


def test_score_by_stratum_skips_unlabelled_rows_and_lists_adjudications():
    gold = {
        "2101.00001": GOLD,
        "2101.00002": {**GOLD, "recipe_origin": "cited", "max_temperature_as_written": ""},
        "2101.00003": {column: "" for column in GOLD},  # not labelled yet
        "2101.00004": {**GOLD, "crucible": "a boat", "_multi_recipe": True},
    }
    predicted = {"2101.00001": GOLD, "2101.00002": GOLD}  # nothing for paper 4
    strata = {"2101.00001": "random", "2101.00002": "enriched", "2101.00003": "random", "2101.00004": "enriched"}
    result = sc.score(gold, predicted, strata, RULES)

    assert result["n_papers"] == 3 and result["n_unlabelled"] == 1
    everything = result["fields"]["all"]
    assert everything["recipe_origin"]["match"] == 1 and everything["recipe_origin"]["mismatch"] == 1
    assert everything["recipe_origin"]["missed"] == 1  # paper 4 has no prediction
    assert everything["max_temperature"]["spurious"] == 1
    assert result["fields"]["random"]["recipe_origin"]["match"] == 1
    assert result["fields"]["enriched"]["recipe_origin"]["mismatch"] == 1
    reasons = {(a["arxiv_id"], a["field"]) for a in result["adjudicate"]}
    assert ("2101.00004", "crucible") in reasons and ("2101.00004", "*") in reasons


def test_sheet_is_read_by_link_even_if_a_spreadsheet_damaged_the_number(tmp_path):
    sheet = tmp_path / "gold.csv"
    with sheet.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["order", "arxiv_id", "link", "title", *LABEL_COLUMNS])
        writer.writerow([1, "2510.2023", "https://arxiv.org/abs/2510.20230", "T", "yes", *[""] * (len(LABEL_COLUMNS) - 1)])
        writer.writerow([1, "2510.2023", "https://arxiv.org/abs/2510.20230", "T", "yes", *[""] * (len(LABEL_COLUMNS) - 1)])
        writer.writerow([2, "arXiv:2101.00001", "https://arxiv.org/abs/2101.00001", "T", "no", *[""] * (len(LABEL_COLUMNS) - 1)])
    rows = sc.read_sheet(sheet)
    assert set(rows) == {"2510.20230", "2101.00001"}
    assert rows["2510.20230"].get("_multi_recipe") is True

    key = tmp_path / "key.csv"
    key.write_text("order,arxiv_id,stratum,seed\n1,arXiv:2510.20230,random,7\n2,arXiv:2101.00001,enriched,7\n")
    assert sc.read_key(key) == {"2510.20230": "random", "2101.00001": "enriched"}


def test_every_scored_column_is_on_the_labelling_sheet():
    assert {column for _, column in sc.FIELDS.values()} <= set(LABEL_COLUMNS)
    assert set(RULES["not_scored_automatically"]) <= set(LABEL_COLUMNS)


def test_series_formula_is_post_hoc_and_off_by_default():
    from kgr import score
    assert score.series_formula("KV3Sb5, CsV3Sb5") == score.series_formula("KV3Sb5 and CsV3Sb5")
    assert score.series_formula("CsV3−xTixSb5 (x = 0, 0.02)") == score.series_formula("CsV3-xTixSb5")
    assert score.series_formula("CsV3Sb5") != score.series_formula("AV3Sb5 (A = K, Rb, Cs)")
    assert score.series_formula("Cs(V0.86Ta0.14)3Sb5") != score.series_formula("Cs(V1-xTax)3Sb5")
    gold = {"1": {"has_growth_paragraph": "yes", "compound_grown": "KV3Sb5 and CsV3Sb5"}}
    pred = {"1": {"has_growth_paragraph": "yes", "compound_grown": "KV3Sb5, CsV3Sb5"}}
    frozen = score.score(gold, pred)
    posthoc = score.score(gold, pred, rules=score.load_rules(
        score.Path(__file__).resolve().parents[1] / "schema" / "scoring_rules_posthoc.json"))
    assert frozen["fields"]["all"]["compound_grown"]["mismatch"] == 1
    assert posthoc["fields"]["all"]["compound_grown"]["match"] == 1
    assert score.score(gold, pred)["fields"]["all"]["compound_grown"]["mismatch"] == 1  # nothing leaks
