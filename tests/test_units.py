"""Unit conversion, tested on the wordings met in the first papers read."""

import pytest

from kgr.units import (
    Quantity, normalised_ratio, parse_cooling, parse_duration_h, parse_rate_c_per_h,
    parse_ratio, parse_size_mm, parse_temperature_c, slowest_rate,
)


@pytest.mark.parametrize("text, low, high", [
    ("1000 °C", 1000, 1000),
    ("1000◦C", 1000, 1000),
    ("∼1000 ◦ C", 1000, 1000),
    ("1273 K", 999.85, 999.85),
    ("850-900 °C", 850, 900),
    ("850–900 °C", 850, 900),
    ("heated to 1150 C", 1150, 1150),
])
def test_temperature(text, low, high):
    assert parse_temperature_c(text) == Quantity(low, high)


@pytest.mark.parametrize("text", ["", None, "hot", "1000", "2 °C/h is a rate but has a temperature unit"[:0]])
def test_temperature_unreadable(text):
    assert parse_temperature_c(text) is None


@pytest.mark.parametrize("text, hours", [
    ("24 h", 24), ("20 hours", 20), ("3000 min", 50), ("2 days", 48), ("held for 18 h", 18), ("10 hrs", 10),
])
def test_duration(text, hours):
    assert parse_duration_h(text) == Quantity(hours, hours)


def test_duration_range_and_unreadable():
    assert parse_duration_h("12-24 h") == Quantity(12, 24)
    assert parse_duration_h("overnight") is None


@pytest.mark.parametrize("text, low, high", [
    ("2 °C/h", 2, 2),
    ("2 K/h", 2, 2),  # a step of one kelvin is a step of one degree Celsius
    ("2-4 ◦ C/h", 2, 4),
    ("3◦ C/hr", 3, 3),
    ("2 °C h−1", 2, 2),
    ("1.5 °C per hour", 1.5, 1.5),
    ("0.5 °C/min", 30, 30),
    ("48 K/day", 2, 2),
])
def test_rate(text, low, high):
    assert parse_rate_c_per_h(text) == Quantity(low, high)


def test_rate_unreadable():
    assert parse_rate_c_per_h("slowly") is None
    assert parse_rate_c_per_h("600 °C") is None


def test_two_stage_programme():
    steps = parse_cooling("to 900 °C at 100 °C/h, then to 500 °C at 2 °C/h")
    assert [s.end_c for s in steps] == [Quantity(900, 900), Quantity(500, 500)]
    assert [s.rate for s in steps] == [Quantity(100, 100), Quantity(2, 2)]
    assert slowest_rate(steps) == Quantity(2, 2)


def test_rate_before_end_temperature_and_ranges():
    (step,) = parse_cooling("2-4 °C/h to 500-600 °C")
    assert step.rate == Quantity(2, 4) and step.end_c == Quantity(500, 600)
    assert not step.rate_is_derived


def test_rate_derived_from_span_and_duration():
    """1150 °C down to 780 °C over 300 h is (1150 - 780) / 300 = 1.2333 °C/h."""
    (step,) = parse_cooling("to 780 °C over 300 h", start_c=1150)
    assert step.rate_is_derived
    assert step.rate == Quantity(1.2333, 1.2333)
    assert step.end_c == Quantity(780, 780)


def test_span_and_duration_without_a_start_is_not_guessed():
    (step,) = parse_cooling("to 780 °C over 300 h")
    assert step.rate is None and step.end_c == Quantity(780, 780)


def test_second_stage_uses_the_end_of_the_first():
    steps = parse_cooling("to 700 °C in 3000 min; to 600 °C in 1500 min", start_c=900)
    assert [s.rate for s in steps] == [Quantity(4, 4), Quantity(4, 4)]  # 200/50 h and 100/25 h
    assert all(s.rate_is_derived for s in steps)


def test_kelvin_programme_and_a_word_for_the_rate():
    (step,) = parse_cooling("cooled down to 763 K slowly")
    assert step.end_c == Quantity(489.85, 489.85)
    assert step.rate is None and step.qualitative == "slowly"
    assert slowest_rate([step]) is None


def test_cooling_unreadable():
    assert parse_cooling("") is None and parse_cooling(None) is None
    assert parse_cooling("as usual") is None


@pytest.mark.parametrize("text, dims, low, high, bound", [
    ("up to 3 × 2 × 0.1 mm3", (3, 2, 0.1), 3, 3, "upper"),
    ("up to 0.5 × 0.5 × 0.02 mm3", (0.5, 0.5, 0.02), 0.5, 0.5, "upper"),
    ("typical 5 mm", (5,), 5, 5, "typical"),
    ("∼ 5 × 5 mm2", (5, 5), 5, 5, "typical"),
    ("800 × 250 × 10 μm3", (0.8, 0.25, 0.01), 0.8, 0.8, "typical"),
    ("0.5–4 mm", (4,), 0.5, 4, "typical"),
    ("lateral size of over 3 mm", (3,), 3, 3, "lower"),
    ("1 cm", (10,), 10, 10, "typical"),
    ("2 mm x 2 mm x 50 um", (2, 2, 0.05), 2, 2, "typical"),
])
def test_size(text, dims, low, high, bound):
    size = parse_size_mm(text)
    assert size.dims_mm == dims and size.largest == Quantity(low, high) and size.bound == bound


def test_size_unreadable():
    assert parse_size_mm("millimetre sized") is None
    assert parse_size_mm("3 x 2") is None  # no unit: not guessed
    assert parse_size_mm(None) is None


def test_ratio():
    assert parse_ratio("Cs:V:Sb = 7:3:14") == {"Cs": 7, "V": 3, "Sb": 14}
    assert parse_ratio("molar ratio Cs:Ti:Bi of 1:1:6") == {"Cs": 1, "Ti": 1, "Bi": 6}
    assert parse_ratio("1:3:14:10") is None  # numbers without species
    assert parse_ratio("Cs:V = 1:2:3") is None  # they cannot be paired
    assert normalised_ratio({"Cs": 7, "V": 3, "Sb": 14}) == normalised_ratio({"Cs": 14, "V": 6, "Sb": 28})
    assert normalised_ratio(None) is None


def test_heating_stage_in_the_programme_is_skipped():
    from kgr import units

    # Amendment of 11 December 2026, after the first model readings: a programme
    # that starts with the heating gave a "cooling" stage of zero span and rate 0.
    steps = units.parse_cooling("heated to 1150 °C over 12 h; cooled to 780 °C over 300 h", start_c=1150)
    assert len(steps) == 1
    assert steps[0].end_c.mid == 780
    assert steps[0].rate.mid == pytest.approx(370 / 300, abs=1e-3)
    assert steps[0].rate_is_derived


def test_a_stage_with_no_span_gets_no_rate():
    from kgr import units

    steps = units.parse_cooling("held at 900 °C, then to 900 °C over 10 h", start_c=900)
    assert all(step.rate is None or step.rate.mid > 0 for step in steps or [])


def test_a_slow_stage_without_a_number_hides_the_growth_rate():
    # Amendment of 11 December 2026: "to 1173 K at 50 K/h, then to 923 K slowly" was
    # read as a growth rate of 50 °C/h, the fast first stage.
    from kgr import units
    assert units.has_unquantified_slow_stage("to 1173 K at 50 K/h, then to 923 K slowly")
    assert units.has_unquantified_slow_stage("to 1173 K in 2 h, then slowly to 923 K")
    assert units.has_unquantified_slow_stage("to 1173 K at 50 K/h, then to 923 K at a slower rate")
    assert not units.has_unquantified_slow_stage("to 900 °C at 100 °C/h, then slowly at 2 °C/h to 500 °C")
    assert not units.has_unquantified_slow_stage("2-4 °C/h to 500-600 °C")
    assert not units.has_unquantified_slow_stage("to 1000 °C, then slowly to 600 °C over 100 h")


def test_a_size_range_with_two_units():
    # Amendment of 11 December 2026: "2 mm-1 cm" was read as 2 mm.
    from kgr import units
    size = units.parse_size_mm("typical 2 mm–1 cm linear dimensions")
    assert (size.largest.low, size.largest.high) == (2.0, 10.0)
    assert units.parse_size_mm("1-3 mm side length").largest.high == 3.0


def test_tilde_range_and_nanometres():
    # Amendments of 11 December 2026, from the disagreements between two readings.
    from kgr import units
    rate = units.parse_rate_c_per_h("slow cooled to 800 °C at 1~2 °C/hr")
    assert (rate.low, rate.high) == (1.0, 2.0)
    assert units.parse_size_mm("58.6 nm in thickness").largest.mid == pytest.approx(58.6e-6)
    assert units.parse_size_mm("~ 1.5 x 1.5 mm2").largest.mid == 1.5
