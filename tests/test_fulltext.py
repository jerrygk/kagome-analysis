"""The recipe patterns, tested on paragraphs written for these tests.

The paragraphs imitate how methods sections are worded. They are not taken
from any paper.
"""

from kgr.fulltext import recipe_signals

ORIGINAL = (
    "Introduction text mentions a transition at 94 K that must be ignored. " * 30
    + "Single crystals of CsV3Sb5 were grown by the self-flux method. Cs, V and Sb "
    "were loaded in an alumina crucible and sealed in a quartz tube. The tube was "
    "heated to 1000 °C, held for 24 h, and cooled to 600 °C at 2 °C/h. Plate-like "
    "crystals with a typical size of 3 × 2 × 0.1 mm3 were obtained."
)
CITING = (
    "Single crystals of KV$_3$Sb$_5$ were grown by a flux method as described "
    "elsewhere [12]. Resistivity was measured in a PPMS down to 1.8 K."
)
THEORY = "We compute the band structure of the kagome lattice within DFT at 0 K."


def test_original_recipe_is_recognised():
    signals = recipe_signals(ORIGINAL)
    assert signals.has_growth_paragraph
    assert signals.gives_rate
    assert signals.rates == [2.0]
    assert 1000 in signals.temperatures and 600 in signals.temperatures
    assert signals.has_numeric_size and signals.sizes_mm == [3.0]
    assert not signals.cites_elsewhere


def test_temperatures_far_from_the_growth_paragraph_are_ignored():
    assert 94 not in recipe_signals(ORIGINAL).temperatures


def test_recipe_cited_from_another_paper():
    signals = recipe_signals(CITING)
    assert signals.has_growth_paragraph
    assert signals.cites_elsewhere
    assert not signals.gives_rate
    assert not signals.has_numeric_size


def test_theory_paper_has_no_growth_paragraph():
    signals = recipe_signals(THEORY)
    assert not signals.has_growth_paragraph
    assert signals.rates == [] and signals.sizes_mm == []


def test_units_as_pdfs_write_them():
    """Extracted PDFs often give '◦C', 'K/h' or 'per hour'."""
    text = (
        "Crystals were grown by the flux method: cooled at 3 K/h, then at "
        "1.5 ◦C per hour. Crystals up to 5 mm were found."
    )
    signals = recipe_signals(text)
    assert signals.rates == [3.0, 1.5]
    assert signals.sizes_mm == [5.0]


def test_overlapping_cues_do_not_count_numbers_twice():
    text = (
        "Sample preparation. Single crystals were grown by the self-flux method "
        "and cooled at 2 °C/h to 600 °C."
    )
    signals = recipe_signals(text)
    assert signals.n_growth_cues >= 2
    assert signals.rates == [2.0]


def test_more_ways_of_pointing_to_another_paper():
    for sentence in (
        "The samples were made with the self-flux method, similar to the growth of KV3Sb5 [4].",
        "Our single crystals were prepared as explained elsewhere [5, 9].",
        "We obtained CsV3Sb5 crystals by a flux growth method [21].",
        "The crystals came from the self-flux method as reported previously.12)",
    ):
        assert recipe_signals(sentence).cites_elsewhere, sentence


def test_methods_heading_far_from_the_first_mention_is_found():
    """A recipe under its own heading, pages after the paper first names the method."""
    text = (
        "Crystals came from a self-flux method [2]. " + "Other results with T < 5 K. " * 200
        + "Crystal growth. The loaded tube was warmed to 850-900 ◦ C, kept there for "
        "18 h, and then brought down slowly at 2-4 ◦ C/h. Flakes up to 0.5 × 0.5 × 0.02 mm3 "
        "were found for P > 0."
    )
    signals = recipe_signals(text)
    assert signals.gives_rate and 4.0 in signals.rates
    assert signals.cites_elsewhere  # both are true of this paper, and both are reported
    assert signals.sizes_mm == [0.5]


def test_rate_written_with_a_negative_exponent():
    """Journals often typeset a rate as '2 °C h−1' and not '2 °C/h'."""
    text = "Crystals were grown by the flux method and cooled at a rate of 2 °C h−1 to 600 °C."
    assert recipe_signals(text).rates == [2.0]
