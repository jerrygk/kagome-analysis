"""The one record type that stage 1 passes around: a paper's metadata."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Paper:
    """Bibliographic facts about one paper, as one search service reported them.

    The same paper usually arrives several times (a preprint from arXiv, the
    journal version from Crossref, both from Semantic Scholar). `merge.py`
    joins those copies into one record, so every field may be missing here.
    """

    title: str
    year: int | None = None
    authors: list[str] = field(default_factory=list)  # family names, in order
    doi: str | None = None  # lower case, no "https://doi.org/"
    arxiv_id: str | None = None  # no version suffix, e.g. "2011.06745"
    venue: str | None = None
    language: str | None = None
    licence: str | None = None  # a licence URL when the service gives one
    abstract: str | None = None  # used for screening only, never published
    sources: set[str] = field(default_factory=set)  # which services saw it
    queries: set[str] = field(default_factory=set)  # which queries found it

    @property
    def first_author(self) -> str | None:
        return self.authors[0] if self.authors else None

    @property
    def paper_id(self) -> str:
        """A stable key: the DOI if there is one, otherwise the arXiv number."""
        if self.doi:
            return f"doi:{self.doi}"
        if self.arxiv_id:
            return f"arxiv:{self.arxiv_id}"
        return f"title:{self.title[:60]}"
