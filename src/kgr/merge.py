"""Join the copies of one paper that different services returned.

The problem. A preprint and its journal version are one piece of work with one
recipe. If they stay as two records, the recipe is counted twice, and every
later statistic is wrong. The data set must hold one row per paper.

The method. Two records are taken to be the same paper when any one of these
holds:

1. they have the same DOI;
2. they have the same arXiv number;
3. they have the same title key and the same first author's family name.

Rule 3 is the weak one, because it is a guess from text. Two guards keep it
in check: the title key must be at least `MIN_TITLE_KEY` characters long, so a
short generic title cannot join two papers, and a pair with two *different*
journal DOIs is never joined by title alone (an erratum or a "Reply" shares a
title with its parent but is another publication).

Preprint servers other than arXiv (Research Square, for example) give their
preprints DOIs of their own. Such a DOI names the preprint, so it does not
count as a "different DOI" in the guard above, and when copies are combined
the journal DOI is the one that is kept.

A fourth, narrower rule covers preprints whose author order differs from the
journal version: a record with a preprint DOI joins a record with the same
title key when that key is at least `MIN_LONG_TITLE_KEY` characters long,
whatever the first author. A title that long does not repeat by chance.

The algorithm is union-find. Each record starts in its own group, every rule
that fires joins two groups, and joining is transitive: if A matches B by DOI
and B matches C by arXiv number, the three end in one group even though A and
C share nothing directly. This is the same idea as finding the connected
components of a graph whose edges are "these two are the same paper".
"""

from __future__ import annotations

from .models import Paper
from .normalise import family_key, is_preprint_doi, title_key

MIN_TITLE_KEY = 25
MIN_LONG_TITLE_KEY = 50


class _Groups:
    """Union-find over the indices 0..n-1."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]  # shorten the path
            i = self.parent[i]
        return i

    def union(self, i: int, j: int) -> None:
        self.parent[self.find(i)] = self.find(j)


def _combine(copies: list[Paper]) -> Paper:
    """Build one record from the copies of one paper.

    A journal record is preferred as the base, because its year and venue are
    those of the published version. Missing fields are filled from the others.
    """
    ordered = sorted(
        copies,
        key=lambda p: (p.doi is None or is_preprint_doi(p.doi), "crossref" not in p.sources),
    )
    merged = Paper(title=ordered[0].title)
    journal_dois = [c.doi for c in ordered if c.doi and not is_preprint_doi(c.doi)]
    if journal_dois:
        merged.doi = journal_dois[0]
    for copy in ordered:
        for name in ("year", "doi", "arxiv_id", "venue", "language", "licence", "abstract"):
            if getattr(merged, name) is None and getattr(copy, name) is not None:
                setattr(merged, name, getattr(copy, name))
        if not merged.authors and copy.authors:
            merged.authors = list(copy.authors)
        merged.sources |= copy.sources
        merged.queries |= copy.queries
    return merged


def merge(papers: list[Paper]) -> list[Paper]:
    groups = _Groups(len(papers))
    by_doi: dict[str, int] = {}
    by_arxiv: dict[str, int] = {}
    by_title: dict[tuple[str, str], list[int]] = {}

    for i, paper in enumerate(papers):
        if paper.doi:
            if paper.doi in by_doi:
                groups.union(i, by_doi[paper.doi])
            by_doi.setdefault(paper.doi, i)
        if paper.arxiv_id:
            if paper.arxiv_id in by_arxiv:
                groups.union(i, by_arxiv[paper.arxiv_id])
            by_arxiv.setdefault(paper.arxiv_id, i)
        key = title_key(paper.title)
        if len(key) >= MIN_TITLE_KEY and paper.first_author:
            by_title.setdefault((key, family_key(paper.first_author)), []).append(i)

    def journal_doi(paper: Paper) -> str | None:
        return None if is_preprint_doi(paper.doi) else paper.doi

    for indices in by_title.values():
        # If the group holds two different journal DOIs, it holds two
        # publications (a paper and its erratum, say). A record without a
        # journal DOI could belong to either, so nothing in the group is
        # joined by title, and no record can act as a bridge between the two.
        if len({journal_doi(papers[i]) for i in indices} - {None}) <= 1:
            for i in indices[1:]:
                groups.union(i, indices[0])

    # Rule 4: a preprint-server record and a record with the same long title.
    by_long_title: dict[str, list[int]] = {}
    for i, paper in enumerate(papers):
        key = title_key(paper.title)
        if len(key) >= MIN_LONG_TITLE_KEY:
            by_long_title.setdefault(key, []).append(i)
    for indices in by_long_title.values():
        preprints = [i for i in indices if is_preprint_doi(papers[i].doi)]
        others = [i for i in indices if not is_preprint_doi(papers[i].doi)]
        journal_dois = {papers[i].doi for i in others if papers[i].doi}
        if preprints and others and len(journal_dois) <= 1:
            for i in preprints + others[1:]:
                groups.union(i, others[0])

    collected: dict[int, list[Paper]] = {}
    for i, paper in enumerate(papers):
        collected.setdefault(groups.find(i), []).append(paper)
    return [_combine(copies) for copies in collected.values()]
