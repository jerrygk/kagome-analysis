from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# The three papers every search must find: the discovery of the AV3Sb5
# family, the first CsV3Sb5 superconductivity report, and the first CsCr3Sb5
# report. Their DOIs are facts checked against the publishers' records.
KNOWN_DOIS = {
    "ortiz2019": "10.1103/physrevmaterials.3.094407",
    "ortiz2020": "10.1103/physrevlett.125.247002",
    "liu2024": "10.1038/s41586-024-07761-x",
}


@pytest.fixture
def fixture_bytes():
    def load(name: str) -> bytes:
        return (FIXTURES / name).read_bytes()

    return load
