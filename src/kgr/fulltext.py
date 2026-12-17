"""Turn a downloaded paper into text, and look for signs of a growth recipe.

This module is a feasibility probe, not the recipe extractor of stage 2. For
each paper it answers three questions that decide how large the final data
set can be:

1. Is there a growth paragraph at all?
2. Does the paper give its own recipe, or does it say the crystals were grown
   "as described elsewhere" and cite another paper?
3. Is a crystal size stated as a number?

The answers come from regular expressions, which are patterns for text. They
are quick and fully explainable, and they are also crude: a pattern can miss a
recipe written in an unusual way, or fire on a temperature that belongs to a
measurement and not to the growth. The numbers they give are therefore a first
estimate that a person has to check on a sample.

Paper text is copyrighted. It is written only to the private cache, and only
counts, numbers and line positions leave this module.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .normalise import plain_body_text

_GROWTH_CUE = re.compile(
    r"crystals? (?:of .{0,60}?)?(?:were|was|are) (?:grown|synthesi[sz]ed|prepared|obtained)"
    r"|(?:were|was) grown (?:by|via|using|from)"
    r"|self-?\s?flux|flux method|flux[- ](?:based )?growth|as (?:the )?flux\b"
    r"|crystal growth|growth of (?:the )?(?:single )?crystals?"
    r"|sample(?:'?s)? (?:preparation|synthesis|growth)|single-?crystal synthesis",
    re.I,
)
# Wordings that hand the recipe to another paper. The last alternative is a
# growth method followed directly by a citation, as in "self-flux method [18]".
_ELSEWHERE = re.compile(
    r"(?:as|were|was) (?:described|reported|detailed|explained|grown as)[^.]{0,40}"
    r"(?:elsewhere|previously|earlier|in (?:ref|refs)\b)"
    r"|(?:described|reported|explained|detailed) (?:in )?(?:elsewhere|previously)"
    r"|(?:following|according to|similar to)[^.]{0,60}(?:ref|previous|earlier|report|\[\d)"
    r"|(?:flux|growth) (?:method|technique)\s?(?:\[\d|\d{1,3}\s?[,.])",
    re.I,
)
_NUMBER = r"(\d+(?:\.\d+)?)"
_DEGREE = r"(?:°\s*C|◦\s*C|º\s*C|\bK\b)"
# A rate is written "2 °C/h", "2 K per hour" or, in journals, "2 °C h−1".
_RATE = re.compile(
    _NUMBER + r"\s*" + _DEGREE + r"\s*(?:(?:/|per\s*)\s*(?:h\b|hour|hr)|h\s*[−–-]\s*1\b)", re.I
)
_TEMPERATURE = re.compile(r"(\d{3,4})\s*" + _DEGREE)
_SIZE_MM = re.compile(
    _NUMBER + r"\s*(?:mm)?\s*[x×]\s*" + _NUMBER + r"\s*(?:mm)?(?:\s*[x×]\s*" + _NUMBER + r")?\s*mm"
    r"|(?:up to|about|around|approximately|~)\s*" + _NUMBER + r"\s*mm",
    re.I,
)


def pdf_to_text(pdf: Path) -> str:
    """Extract the text layer of a PDF with poppler's ``pdftotext``."""
    result = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", str(pdf), "-"],
        check=True, capture_output=True,
    )
    return result.stdout.decode("utf-8", errors="replace")


@dataclass
class RecipeSignals:
    """What the patterns found near the growth cues of one paper."""

    n_growth_cues: int = 0
    cites_elsewhere: bool = False
    rates: list[float] = field(default_factory=list)  # as written, per hour
    temperatures: list[int] = field(default_factory=list)  # as written, °C or K
    sizes_mm: list[float] = field(default_factory=list)  # largest edge of each size
    cue_offsets: list[int] = field(default_factory=list)  # character positions

    @property
    def has_growth_paragraph(self) -> bool:
        return self.n_growth_cues > 0

    @property
    def gives_rate(self) -> bool:
        """A heating or cooling rate is given near a growth cue.

        This is the best single sign of a recipe of the paper's own, and it is
        only a sign: the pattern reads any rate, so a heating ramp counts, and
        so does a rate quoted in a review.
        """
        return bool(self.rates)

    @property
    def has_numeric_size(self) -> bool:
        return bool(self.sizes_mm)


def recipe_signals(text: str, window: int = 1200) -> RecipeSignals:
    """Search a window of text after each growth cue for recipe numbers.

    Only the neighbourhood of a cue is searched, because a paper is full of
    temperatures (transition temperatures, measurement temperatures) that have
    nothing to do with the furnace programme.
    """
    text = plain_body_text(text)
    signals = RecipeSignals()
    spans: list[tuple[int, int]] = []
    for cue in _GROWTH_CUE.finditer(text):
        signals.n_growth_cues += 1
        signals.cue_offsets.append(cue.start())
        start, end = max(0, cue.start() - 200), cue.start() + window
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], end)  # overlapping windows become one
        else:
            spans.append((start, end))
    for start, end in spans:
        near = text[start:end]
        signals.cites_elsewhere |= bool(_ELSEWHERE.search(near))
        signals.rates += [float(m.group(1)) for m in _RATE.finditer(near)]
        signals.temperatures += [int(m.group(1)) for m in _TEMPERATURE.finditer(near)]
        for match in _SIZE_MM.finditer(near):
            numbers = [float(g) for g in match.groups() if g]
            if numbers:
                signals.sizes_mm.append(max(numbers))
    return signals
