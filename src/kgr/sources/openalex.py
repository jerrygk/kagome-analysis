"""OpenAlex: an open index of papers and of who cites whom.

It is used here for citation chasing, which is a second way of finding
papers that does not depend on wording. Nearly every experimental paper on
the AV3Sb5 family cites the paper that discovered it, so the list of papers
citing a few anchor papers is close to the list of papers on the family, even
when a title names no compound and a keyword search would miss it.

OpenAlex also lists every place a paper can be read, which is how a journal
article is linked to its arXiv preprint.

Results are paged by page number, which works without an account for the
first 10,000 results. A fixed sort order keeps the pages consistent.

API reference: https://docs.openalex.org
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from ..models import Paper
from ..normalise import arxiv_id_from_doi, norm_arxiv_id, norm_doi, plain_formulae

NAME = "openalex"
_SELECT = (
    "id,doi,title,publication_year,language,type,authorships,"
    "primary_location,locations,abstract_inverted_index"
)
_KEEP_TYPES = {"article", "preprint", "review", "dissertation", "letter"}


def work_url(doi: str) -> str:
    """The address of one paper's record, looked up by DOI."""
    return f"https://api.openalex.org/works/doi:{doi}?select=id,cited_by_count,title"


def parse_work_id(body: bytes) -> tuple[str, int]:
    """Return the OpenAlex identifier ("W...") and the citation count."""
    record = json.loads(body)
    return record["id"].rsplit("/", 1)[-1], int(record.get("cited_by_count") or 0)


PER_PAGE = 200


def build_cites_url(work_ids: list[str], page: int = 1, per_page: int = PER_PAGE) -> str:
    """Papers that cite any of `work_ids` (the "|" means "or"), oldest first."""
    params = {
        "filter": "cites:" + "|".join(work_ids),
        "per-page": per_page,
        "page": page,
        "sort": "publication_date:asc",
        "select": _SELECT,
    }
    return "https://api.openalex.org/works?" + urlencode(params)


def abstract_text(inverted: dict[str, list[int]] | None) -> str | None:
    """Rebuild an abstract from OpenAlex's word-position index.

    OpenAlex stores an abstract as {word: [positions]}. Placing every word at
    its positions and reading them in order gives the text back.
    """
    if not inverted:
        return None
    placed = sorted((pos, word) for word, positions in inverted.items() for pos in positions)
    return " ".join(word for _, word in placed)


def _arxiv_id(item: dict) -> str | None:
    for location in item.get("locations") or []:
        url = location.get("landing_page_url") or ""
        if "arxiv.org/abs/" in url:
            return norm_arxiv_id(url.split("arxiv.org/abs/", 1)[1])
    return None


def parse(body: bytes, query: str = "") -> tuple[list[Paper], int]:
    """Return the papers on one page and the total number of results."""
    payload = json.loads(body)
    meta = payload.get("meta") or {}
    papers = []
    for item in payload.get("results") or []:
        if not item.get("title") or item.get("type") not in _KEEP_TYPES:
            continue
        primary = item.get("primary_location") or {}
        source = primary.get("source") or {}
        names = [(a.get("author") or {}).get("display_name") or "" for a in item.get("authorships") or []]
        abstract = abstract_text(item.get("abstract_inverted_index"))
        doi = norm_doi(item.get("doi"))
        arxiv_id = _arxiv_id(item) or arxiv_id_from_doi(doi)
        if arxiv_id_from_doi(doi):
            doi = None  # the preprint's own DOI is not the paper's DOI
        papers.append(
            Paper(
                title=plain_formulae(item["title"]),
                year=item.get("publication_year"),
                authors=[n.split()[-1] for n in names if n.split()],
                doi=doi,
                arxiv_id=arxiv_id,
                venue=source.get("display_name"),
                language=item.get("language"),
                licence=primary.get("license"),
                abstract=plain_formulae(abstract) if abstract else None,
                sources={NAME},
                queries={query} if query else set(),
            )
        )
    return papers, int(meta.get("count") or 0)
