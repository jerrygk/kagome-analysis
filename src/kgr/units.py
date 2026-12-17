"""Turn values "as written" in a paper into numbers in fixed units.

Labels and model outputs both record a value the way the paper writes it
("1273 K", "to 780 °C over 300 h", "up to 3 × 2 × 0.1 mm3"). Before two such
strings can be compared they must be brought to the same units: degrees
Celsius, hours, degrees per hour, millimetres. Keeping the reading of a paper
(done by a person or a model) apart from the conversion (done here, by rule)
means a disagreement can be traced to one or the other.

Every parser returns ``None`` when it cannot read the text. ``None`` never
means "wrong": a value that cannot be read is set aside for a person to
decide, and is not counted against anyone.

A quantity is stored as a closed interval ``(low, high)``. A single value has
``low == high``. A range such as "850-900 °C" keeps both ends, because
collapsing it to one number would invent precision the paper does not give.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

_NUM = r"(\d+(?:\.\d+)?)"
# "~" between two numbers is a range in many papers ("1~2 °C/h"); before a single number
# it means "about", which _APPROX handles. (Amendment of 11 December.)
_DASH = r"\s*(?:-|–|—|−|~|∼|～|to)\s*"
_RANGE = _NUM + r"(?:" + _DASH + _NUM + r")?"
_DEG_C = r"(?:°\s*C|◦\s*C|º\s*C|deg(?:rees)?\s*C|\bC\b)"
_KELVIN = r"\bK\b"
_APPROX = re.compile(r"^(?:about|around|approximately|roughly|typical(?:ly)?|~|∼|≈|ca\.?)\s*", re.I)
_UPPER = re.compile(r"\b(?:up to|as large as|maximum|max\.?|at most)\b", re.I)
_LOWER = re.compile(r"\b(?:over|more than|larger than|exceeding|at least|>)", re.I)


@dataclass(frozen=True)
class Quantity:
    """A value or a range, in the unit named by the function that made it."""

    low: float
    high: float

    @property
    def is_range(self) -> bool:
        return self.low != self.high

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2


def clean(text: str | None) -> str:
    """Normalise the characters of a cell: one kind of dash, cross and space."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("×", "x").replace("∗", "x").replace("*", "x")
    return re.sub(r"\s+", " ", text).strip()


def _quantity(a: str, b: str | None, convert=lambda v: v) -> Quantity:
    low, high = float(a), float(b) if b else float(a)
    low, high = convert(low), convert(high)
    return Quantity(min(low, high), max(low, high))


def parse_temperature_c(text: str | None) -> Quantity | None:
    """"1000 °C" -> 1000; "1273 K" -> 1000 (rounded to 0.01); "850-900 °C" -> a range."""
    text = clean(text)
    match = re.search(_RANGE + r"\s*" + _DEG_C, text)
    if match:
        return _quantity(match.group(1), match.group(2))
    match = re.search(_RANGE + r"\s*" + _KELVIN, text)
    if match:
        return _quantity(match.group(1), match.group(2), lambda kelvin: round(kelvin - 273.15, 2))
    return None


_TIME_UNITS = {"h": 1.0, "hr": 1.0, "hrs": 1.0, "hour": 1.0, "hours": 1.0,
               "min": 1 / 60, "mins": 1 / 60, "minute": 1 / 60, "minutes": 1 / 60,
               "d": 24.0, "day": 24.0, "days": 24.0, "week": 168.0, "weeks": 168.0}


def parse_duration_h(text: str | None) -> Quantity | None:
    """"24 h" -> 24; "3000 min" -> 50; "2 days" -> 48; "12-24 h" -> a range."""
    text = clean(text)
    match = re.search(_RANGE + r"\s*(hours?|hrs?|h|minutes?|mins?|days?|d|weeks?)\b", text, re.I)
    if not match:
        return None
    factor = _TIME_UNITS[match.group(3).lower()]
    return _quantity(match.group(1), match.group(2), lambda value: round(value * factor, 4))


_RATE = re.compile(
    _RANGE + r"\s*(?:" + _DEG_C + "|" + _KELVIN + r")\s*(?:(?:/|per)\s*(h|hr|hour|min|minute|d|day)\b|(h|min)\s*[−–-]\s*1)",
    re.I,
)


def parse_rate_c_per_h(text: str | None) -> Quantity | None:
    """"2 °C/h" -> 2; "2-4 K/h" -> a range; "0.5 °C/min" -> 30; "2 °C h−1" -> 2.

    A temperature step is the same size in kelvin and in degrees Celsius, so
    "K/h" and "°C/h" are the same rate and need no conversion.
    """
    match = _RATE.search(clean(text))
    if not match:
        return None
    unit = (match.group(3) or match.group(4)).lower()
    per_hour = {"h": 1.0, "hr": 1.0, "hour": 1.0, "min": 60.0, "minute": 60.0, "d": 1 / 24, "day": 1 / 24}[unit]
    return _quantity(match.group(1), match.group(2), lambda value: round(value * per_hour, 4))


@dataclass(frozen=True)
class CoolingStep:
    """One stage of a programme, after the hold at the maximum temperature."""

    end_c: Quantity | None = None  # the temperature the stage ends at
    rate: Quantity | None = None  # in °C per hour
    rate_is_derived: bool = False  # computed from a span and a duration
    qualitative: str | None = None  # "slowly", "quenched", ... when no number is given


_QUALITATIVE = re.compile(r"\b(slow(?:ly)?|rapid(?:ly)?|fast|quench(?:ed)?|furnace[- ]cool(?:ed|ing)?|natural(?:ly)?)\b", re.I)


def parse_cooling(text: str | None, start_c: float | None = None) -> list[CoolingStep] | None:
    """Read a programme such as "to 900 °C at 100 °C/h, then to 500 °C at 2 °C/h".

    Stages are split at "then", ";" and "and then". A stage written as a span
    and a duration ("to 780 °C over 300 h") has its rate derived from the
    temperature where the stage starts: `start_c` for the first stage, and
    the end of the previous stage afterwards. Without a start the rate stays
    unknown, and it is not guessed.
    """
    text = clean(text)
    if not text:
        return None
    steps: list[CoolingStep] = []
    previous_end = start_c
    for part in re.split(r"\s*(?:;|,?\s*(?:and\s+)?then\b|,\s*(?=(?:and\s+)?(?:to|down to|cooled)\b))\s*", text, flags=re.I):
        if not part:
            continue
        # A heating stage written into the programme ("heated to 1150 °C over 12 h")
        # is not part of the cooling, and its span from the start would be zero.
        if re.search(r"\b(?:heat(?:ed|ing)?|ramp(?:ed)? up|warm(?:ed)?)\b", part, re.I) \
                and not re.search(r"\bcool", part, re.I):
            continue
        rate = parse_rate_c_per_h(part)
        # Remove the rate before looking for the end temperature, so that the
        # "2 °C" of "2 °C/h" is not read as a temperature.
        remainder = _RATE.sub(" ", part)
        end = None
        end_match = re.search(r"(?:to|until|down to|reach(?:ing|ed)?)\s*((?:\d[^,;]*?)(?:" + _DEG_C + "|" + _KELVIN + "))", remainder, re.I)
        if end_match:
            end = parse_temperature_c(end_match.group(1))
        derived = False
        if rate is None and end is not None and previous_end is not None:
            duration = parse_duration_h(re.sub(r".*?\b(?:over|in|within|during)\b", "", remainder, count=1, flags=re.I)) \
                if re.search(r"\b(?:over|in|within|during)\b", remainder, re.I) else None
            if duration and not duration.is_range and not end.is_range and duration.low > 0:
                value = round(abs(previous_end - end.mid) / duration.low, 4)
                if value > 0:  # no span, no rate
                    rate, derived = Quantity(value, value), True
        word = _QUALITATIVE.search(part)
        qualitative = word.group(1).lower() if word and rate is None else None
        if rate is None and end is None and qualitative is None:
            continue
        steps.append(CoolingStep(end_c=end, rate=rate, rate_is_derived=derived, qualitative=qualitative))
        if end is not None:
            previous_end = end.mid
    return steps or None


_SPLIT = r"\s*(?:;|,?\s*(?:and\s+)?then\b|,\s*(?=(?:and\s+)?(?:to|down to|cooled)\b))\s*"


def has_unquantified_slow_stage(text: str | None) -> bool:
    """True when a stage says it was slow but gives no rate ("then slowly to 923 K").

    In such a programme the slow stage is the one in which the crystals grow, so the
    slowest *numbered* stage is not the growth rate, and the growth rate is unknown.
    """
    for part in re.split(_SPLIT, clean(text), flags=re.I):
        # A slow stage with a span and a duration ("slowly to 600 °C over 100 h") has a
        # derivable rate, which parse_cooling computes, so it is not unquantified.
        has_duration = re.search(r"\b(?:over|in|within|during)\s+\d", part, re.I)
        if re.search(r"\bslow", part, re.I) and parse_rate_c_per_h(part) is None and not has_duration:
            return True
    return False


def slowest_rate(steps: list[CoolingStep] | None) -> Quantity | None:
    """The slowest stage with a number: the stage in which the crystals grow."""
    rates = [step.rate for step in steps or [] if step.rate is not None]
    return min(rates, key=lambda rate: rate.mid) if rates else None


@dataclass(frozen=True)
class Size:
    """A crystal size in millimetres."""

    dims_mm: tuple[float, ...] = field(default_factory=tuple)  # largest first
    largest: Quantity | None = None  # the largest dimension, possibly a range
    bound: str = "typical"  # "typical", "upper" ("up to 3 mm") or "lower" ("over 3 mm")


_LENGTH_UNITS = {"mm": 1.0, "cm": 10.0, "um": 1e-3, "µm": 1e-3, "μm": 1e-3, "micron": 1e-3, "microns": 1e-3,
                 "nm": 1e-6}
_UNIT = r"(mm|cm|µm|μm|um|microns?|nm)"


def parse_size_mm(text: str | None) -> Size | None:
    """"up to 3 x 2 x 0.1 mm3" -> (3, 2, 0.1), upper bound; "0.5-4 mm" -> a range;
    "800 x 250 x 10 μm3" -> (0.8, 0.25, 0.01)."""
    text = clean(text)
    if not text:
        return None
    bound = "upper" if _UPPER.search(text) else "lower" if _LOWER.search(text) else "typical"
    product = re.search(
        _NUM + r"\s*" + _UNIT + r"?\s*x\s*" + _NUM + r"\s*" + _UNIT + r"?(?:\s*x\s*" + _NUM + r")?\s*" + _UNIT + r"\s*[23]?",
        text, re.I,
    )
    if product:
        numbers = [product.group(1), product.group(3), product.group(5)]
        units = [product.group(2), product.group(4), product.group(6)]
        final = product.group(6).lower()
        dims = []
        for number, unit in zip(numbers, units):
            if number is None:
                continue
            dims.append(round(float(number) * _LENGTH_UNITS[(unit or final).lower()], 9))
        dims.sort(reverse=True)
        return Size(tuple(dims), Quantity(dims[0], dims[0]), bound)
    # A range whose two ends carry different units: "2 mm-1 cm" (amendment of 11 December).
    mixed = re.search(_NUM + r"\s*" + _UNIT + r"\s*[-–—]\s*(?:to\s*)?" + _NUM + r"\s*" + _UNIT + r"\b", text, re.I)
    if mixed:
        low = float(mixed.group(1)) * _LENGTH_UNITS[mixed.group(2).lower()]
        high = float(mixed.group(3)) * _LENGTH_UNITS[mixed.group(4).lower()]
        largest = Quantity(round(min(low, high), 9), round(max(low, high), 9))
        return Size((largest.high,), largest, bound)
    single = re.search(_RANGE + r"\s*" + _UNIT + r"\b", text, re.I)
    if single:
        factor = _LENGTH_UNITS[single.group(3).lower()]
        largest = _quantity(single.group(1), single.group(2), lambda value: round(value * factor, 9))
        return Size((largest.high,), largest, bound)
    return None


def parse_ratio(text: str | None) -> dict[str, float] | None:
    """"Cs:V:Sb = 7:3:14" -> {"Cs": 7, "V": 3, "Sb": 14}.

    Returns None when the species and the numbers cannot be paired, for
    example when only numbers are given.
    """
    text = clean(text)
    match = re.search(r"([A-Za-z][A-Za-z0-9/]*(?:\s*:\s*[A-Za-z][A-Za-z0-9/]*)+)\s*(?:=|of|is|in a ratio of)?\s*(\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+)", text)
    if not match:
        return None
    species = [s.strip() for s in match.group(1).split(":")]
    parts = [float(v) for v in match.group(2).split(":")]
    if len(species) != len(parts):
        return None
    return dict(zip(species, parts))


def normalised_ratio(ratio: dict[str, float] | None) -> dict[str, float] | None:
    """Scale a ratio so that its parts sum to one (7:3:14 and 14:6:28 agree)."""
    if not ratio or sum(ratio.values()) <= 0:
        return None
    total = sum(ratio.values())
    return {species: round(parts / total, 4) for species, parts in ratio.items()}
