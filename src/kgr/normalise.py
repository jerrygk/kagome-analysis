"""Bring identifiers and titles into one canonical form.

Why this exists. Three services describe the same paper in three ways:

* a DOI may come as ``10.1103/PhysRevLett.125.247002``, with a
  ``https://doi.org/`` prefix, or in a different letter case (DOIs are
  case-insensitive);
* an arXiv number may come as ``2011.06745``, ``arXiv:2011.06745v2`` or a URL;
* a chemical formula in a title may be plain (``CsV3Sb5``), TeX
  (``CsV$_3$Sb$_5$``), HTML (``CsV<sub>3</sub>Sb<sub>5</sub>``), MathML
  (one tag per symbol) or Unicode subscripts (``CsV₃Sb₅``).

Two records can only be recognised as the same paper after both sides have been
reduced to the same string, so every comparison in this package goes through
the functions below.
"""

from __future__ import annotations

import re
import unicodedata

_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋ₓ", "0123456789+-x")
# A tag starts with a letter (or "/" and a letter) straight after "<". The
# limits stop a stray "<" in running text, as in "T < 5 K", from being read
# as the start of a tag and swallowing everything up to the next ">".
_TAG = re.compile(r"</?[A-Za-z][^<>]{0,200}>")
_MATHML = re.compile(r"<mml:math\b.*?</mml:math>", re.S)
_TEX_COMMAND = re.compile(r"\\(?:mathrm|rm|text|textit|it|bf|mathbf|mathit)\b")
_NEW_ARXIV = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?", re.I)
_OLD_ARXIV = re.compile(r"([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", re.I)


def norm_doi(raw: str | None) -> str | None:
    """Return a bare, lower-case DOI, or None if `raw` does not hold one."""
    if not raw:
        return None
    doi = raw.strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
    doi = doi.strip().lower()
    return doi if doi.startswith("10.") and "/" in doi else None


# DOI prefixes of preprint servers. A DOI under one of these names a preprint,
# not the published paper, so it must never stand in for the journal DOI.
PREPRINT_DOI_PREFIXES = (
    "10.48550/",  # arXiv
    "10.21203/",  # Research Square
    "10.26434/",  # ChemRxiv
    "10.1101/",  # bioRxiv and medRxiv
    "10.2139/",  # SSRN
)


def is_preprint_doi(doi: str | None) -> bool:
    return bool(doi) and doi.startswith(PREPRINT_DOI_PREFIXES)


def arxiv_id_from_doi(doi: str | None) -> str | None:
    """arXiv gives every preprint a DOI of the form 10.48550/arXiv.<number>."""
    if doi and doi.lower().startswith("10.48550/arxiv."):
        return norm_arxiv_id(doi[len("10.48550/arxiv."):])
    return None


def norm_arxiv_id(raw: str | None) -> str | None:
    """Return an arXiv number without prefix, URL or version suffix."""
    if not raw:
        return None
    text = raw.strip()
    match = _NEW_ARXIV.search(text) or _OLD_ARXIV.search(text)
    return match.group(1).lower() if match else None


def plain_formulae(text: str) -> str:
    """Rewrite TeX, HTML and Unicode subscripts so formulae read ``CsV3Sb5``."""
    text = unicodedata.normalize("NFKC", text.translate(_SUBSCRIPTS))
    # Crossref often holds a formula as MathML, one tag per symbol with line
    # breaks between the tags. Inside such a block the spaces mean nothing.
    text = _MATHML.sub(lambda m: re.sub(r"\s+", "", _TAG.sub("", m.group(0))), text)
    text = _TAG.sub("", text)
    text = _TEX_COMMAND.sub("", text)
    # Drop the TeX characters that only mark sub- and superscripts.
    text = re.sub(r"[$_{}^\\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def plain_body_text(text: str) -> str:
    """Light clean-up for the full text of a paper: one space between words.

    Full text is not passed through `plain_formulae`, because a methods
    section is full of "<", ">", "_" and "^" that are real content there.
    """
    text = unicodedata.normalize("NFKC", text.translate(_SUBSCRIPTS))
    return re.sub(r"\s+", " ", text).strip()


def compact(text: str) -> str:
    """Lower-case `text` with formulae made plain and all spaces removed.

    Used for formula matching, because "Cs V 3 Sb 5" and "CsV3Sb5" must agree.
    """
    return re.sub(r"\s+", "", plain_formulae(text)).lower()


def title_key(title: str) -> str:
    """A key that is equal for two spellings of the same title.

    Only letters and digits survive, so punctuation, case, spacing and the
    way a formula was typeset cannot make two copies of a title differ.
    """
    return re.sub(r"[^0-9a-z]+", "", plain_formulae(title).lower())


def family_key(name: str | None) -> str:
    """A key for an author's family name ("Ortiz", "ORTIZ", "Örtiz" agree)."""
    if not name:
        return ""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]+", "", ascii_name.lower())
