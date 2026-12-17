"""Decide which search hits are about the compounds this project covers.

A search service returns anything loosely related to the query, so most hits
are not wanted. The screen is deliberately simple and transparent: a paper is
a *candidate* when its title or abstract names one of the target compounds.
It does not try to judge whether the paper contains a growth recipe, because
that cannot be seen from an abstract. Almost every experimental paper on
these compounds has a methods paragraph that either gives a recipe or cites
one, and both cases are data for this project. Papers with no growth
paragraph (theory papers, for example) drop out at the full-text stage.

Scope, version 0.1: the "135" kagome family, AM3X5.

* AV3Sb5 with A = K, Rb, Cs, including doped crystals such as
  CsV3-xTixSb5, Cs(V1-xNbx)3Sb5 and CsV3Sb5-xSnx;
* CsCr3Sb5;
* ATi3Bi5 with A = Rb, Cs.
"""

from __future__ import annotations

import re

from .models import Paper
from .normalise import compact

# Patterns are matched against `compact(text)`: lower case, no spaces, and
# formulae written plainly, so "Cs V$_3$ Sb$_5$" has become "csv3sb5".
_COMPOUNDS: dict[str, re.Pattern[str]] = {
    "AV3Sb5": re.compile(r"(?:cs|rb|k|a)v3sb5"),
    "AV3Sb5-doped": re.compile(
        r"v3-x[a-z]{1,2}xsb5"  # CsV3-xTixSb5
        r"|\(v1-x[a-z]{1,2}x\)3sb5"  # Cs(V1-xNbx)3Sb5
        r"|v3sb5-x[a-z]{1,2}x"  # CsV3Sb5-xSnx
    ),
    "CsCr3Sb5": re.compile(r"cscr3sb5"),
    "ATi3Bi5": re.compile(r"(?:cs|rb|a)ti3bi5"),
}

_GROWTH_TERMS = (
    "single crystal", "single-crystal", "flux", "crystal growth", "synthesis",
    "单晶", "助熔剂", "晶体生长",  # Chinese
    "単結晶", "フラックス", "結晶育成",  # Japanese
)


def compounds_named(text: str | None) -> set[str]:
    """Return the target compound families named in `text`."""
    if not text:
        return set()
    squeezed = compact(text)
    return {name for name, pattern in _COMPOUNDS.items() if pattern.search(squeezed)}


def screen(paper: Paper) -> dict:
    """Return why a paper is, or is not, a candidate.

    The result is a small record of reasons, so that every keep-or-drop
    decision can be read and checked by hand.
    """
    in_title = compounds_named(paper.title)
    in_abstract = compounds_named(paper.abstract)
    text = f"{paper.title} {paper.abstract or ''}".lower()
    growth_terms = sorted(term for term in _GROWTH_TERMS if term in text)
    return {
        "candidate": bool(in_title or in_abstract),
        "compounds": sorted(in_title | in_abstract),
        "compound_in_title": bool(in_title),
        "growth_terms": growth_terms,
    }
