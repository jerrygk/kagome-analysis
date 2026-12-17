"""The schema draft and its example must stay consistent with each other.

A full JSON Schema validator is added in stage 3. Until then these checks
cover what can go wrong by hand-editing: broken JSON, a missing required
field, a value outside an enumeration, and a number outside its range.
"""

import json
from pathlib import Path

SCHEMA_DIR = Path(__file__).parent.parent / "schema"
SCHEMA = json.loads((SCHEMA_DIR / "growth_record.schema.json").read_text())
EXAMPLE = json.loads((SCHEMA_DIR / "example_record.json").read_text())


def problems(value, schema, path="record"):
    """A small recursive check of required keys, enums, types and ranges."""
    found = []
    if "const" in schema and value != schema["const"]:
        found.append(f"{path}: expected {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{path}: {value!r} not allowed")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            found.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            found.append(f"{path}: above {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            found.append(f"{path}: not above {schema['exclusiveMinimum']}")
    if isinstance(value, dict) and "properties" in schema:
        for key in schema.get("required", []):
            if key not in value:
                found.append(f"{path}: missing {key}")
        for key, item in value.items():
            if key in schema["properties"]:
                found += problems(item, schema["properties"][key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                found.append(f"{path}: unknown field {key}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            found += problems(item, schema["items"], f"{path}[{i}]")
    return found


def test_example_record_fits_the_schema():
    assert problems(EXAMPLE, SCHEMA) == []


def test_failed_outcome_is_expressible():
    record = json.loads(json.dumps(EXAMPLE))
    record["outcome"] = {"status": "failed", "failure_mode": "overflow_or_leak", "phases_found": ["CrSb"]}
    record["visibility"] = "private_until_permission"
    assert problems(record, SCHEMA) == []


def test_unit_mistakes_are_caught():
    kelvin_as_celsius = json.loads(json.dumps(EXAMPLE))
    kelvin_as_celsius["programme"]["max_temperature_c"] = 1473  # 1200 C entered in kelvin
    assert problems(kelvin_as_celsius, SCHEMA)

    microns_as_mm = json.loads(json.dumps(EXAMPLE))
    microns_as_mm["outcome"]["largest_dimension_mm"] = 500  # 0.5 mm entered in micrometres
    assert problems(microns_as_mm, SCHEMA)


def test_unknown_status_and_missing_outcome_are_rejected():
    bad = json.loads(json.dumps(EXAMPLE))
    bad["outcome"]["status"] = "great"
    assert problems(bad, SCHEMA)
    del bad["outcome"]
    assert any("missing outcome" in p for p in problems(bad, SCHEMA))
