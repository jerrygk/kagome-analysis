"""Stage 3: from a reader's answer to a checked record."""
import json
from pathlib import Path

import pytest

from kgr import extraction, records

ROOT = Path(__file__).resolve().parents[1]


def answer(**fields):
    recipe = {column: "" for column in extraction.OUTPUT_COLUMNS}
    recipe.update(has_growth_paragraph="yes", recipe_origin="original", compound_grown="CsV3Sb5", method="self_flux")
    recipe.update(fields)
    return {"arxiv_id": "2101.00001", "recipes": [recipe]}


def build_one(**fields):
    built, rows = records.build([answer(**fields)], {"2101.00001": {"doi": "10.1/x", "year": "2021"}})
    return built[0], rows[0]


def test_the_worked_example_is_parsed():
    record, row = build_one(
        compound_grown="CsCr3Sb5", max_temperature_as_written="850-900 °C", hold_time_as_written="18 h",
        cooling_as_written="2-4 °C/h to 500-600 °C", crystal_size_as_written="up to 0.5 × 0.5 × 0.02 mm3",
        size_refers_to="as_grown_crystal", size_basis="stated_maximum", crucible="alumina",
    )
    assert record["family"] == "CsCr3Sb5"
    assert record["programme"]["max_temperature_c"] == 875
    assert record["programme"]["hold_time_h"] == 18
    assert row["slowest_rate_c_per_h"] == "3" and row["slowest_rate_low"] == "2" and row["slowest_rate_high"] == "4"
    assert row["final_temperature_c"] == "550"
    assert record["outcome"]["largest_dimension_mm"] == 0.5 and row["size_bound"] == "upper"
    assert row["checks_failed"] == ""


def test_the_record_is_valid_against_the_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "schema" / "growth_record.schema.json").read_text())
    record, _ = build_one(max_temperature_as_written="1273 K", cooling_as_written="to 763 K at 2 K/h")
    jsonschema.validate(record, schema)
    assert record["programme"]["max_temperature_c"] == pytest.approx(999.85)


@pytest.mark.parametrize("fields, check", [
    (dict(max_temperature_as_written="1273 °C"), "max_temperature_implausible"),  # kelvin read as °C
    (dict(crystal_size_as_written="800 mm", size_refers_to="as_grown_crystal"), "size_implausible"),  # µm read as mm
    (dict(cooling_as_written="at 2000 °C/h to 500 °C"), "rate_implausible"),
    (dict(max_temperature_as_written="900 °C", cooling_as_written="at 2 °C/h to 950 °C"), "cooling_ends_above_maximum"),
    (dict(recipe_origin="cited", max_temperature_as_written="1000 °C"), "cited_but_programme_given"),
    (dict(crystal_size_as_written="3 mm"), "size_without_basis"),
    (dict(max_temperature_as_written="very hot"), "unparsed_max_t"),
    (dict(notes="printed 7800 C, read as 780 C"), "reader_interpreted_text"),
    (dict(cooling_as_written="to 900 °C at 50 °C/h, then slowly to 650 °C"), "growth_rate_not_given"),
])
def test_rule_checks_flag_but_do_not_change(fields, check):
    record, row = build_one(**fields)
    assert check in row["checks_failed"].split(";")
    assert check in record["extraction"]["checks_failed"]


def test_papers_without_growth_text_give_no_record():
    no = extraction.no_passage_answer("2101.00002")
    built, rows = records.build([no], {})
    assert built == [] and rows == []


def test_same_recipe_same_key():
    _, a = build_one(max_temperature_as_written="1000 °C", cooling_as_written="2 °C/h to 500 °C")
    _, b = build_one(max_temperature_as_written="1273.15 K", cooling_as_written="to 500 °C at 2 K/h")
    assert a["recipe_key"] == b["recipe_key"]


@pytest.mark.parametrize("compound, family", [
    ("CsV3Sb5", "AV3Sb5"), ("(K,Rb,Cs)V3Sb5", "AV3Sb5"), ("Cs(V0.86Ta0.14)3Sb5", "AV3Sb5-doped"),
    ("CsV3-xTixSb5", "AV3Sb5-doped"), ("RbTi3Bi5", "ATi3Bi5"), ("CsCr3Sb5", "CsCr3Sb5"), ("ScV6Sn6", "other"),
])
def test_family_of(compound, family):
    assert records.family_of(compound) == family


def test_first_author_of_a_reference_entry():
    assert records.first_author("B. R. Ortiz, L. C. Gomes (entry truncated)") == "Ortiz"
    assert records.first_author("Ortiz, Phys. Rev. Mater. 3, 094407 (2019)") == "Ortiz"
    assert records.first_author("See Supplemental Material") == ""
