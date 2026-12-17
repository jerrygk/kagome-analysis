"""Crossref: the registry that issues DOIs for most journals.

Crossref knows the published version of a paper (journal, year, licence) but
rarely its preprint. Its search is a relevance-ranked text search over
titles, authors and journal names, so a query returns a long tail of loosely
related papers, and `screen.py` decides afterwards which ones to keep.

API reference: https://api.crossref.org/swagger-ui/index.html
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from ..models import Paper
from ..normalise import norm_doi, plain_formulae

NAME = "crossref"
_SELECT = "DOI,title,author,issued,type,license,container-title,abstract"
_KEEP_TYPES = {"journal-article", "posted-content", "proceedings-article", "dissertation"}


def build_url(query: str, rows: int = 50, offset: int = 0) -> str:
    params = {
        "query.bibliographic": query,
        "rows": rows,
        "offset": offset,
        "select": _SELECT,
    }
    return "https://api.crossref.org/works?" + urlencode(params)


def _licence(item: dict) -> str | None:
    """Pick the licence of the version of record, if one is listed."""
    licences = item.get("license") or []
    for wanted in ("vor", "unspecified", "am", "tdm"):
        for entry in licences:
            if entry.get("content-version") == wanted and entry.get("URL"):
                return entry["URL"]
    return None


def parse(body: bytes, query: str = "") -> tuple[list[Paper], int]:
    """Return the papers in one page of results and the total number of hits."""
    message = json.loads(body)["message"]
    papers = []
    for item in message.get("items", []):
        titles = item.get("title") or []
        if not titles or item.get("type") not in _KEEP_TYPES:
            continue
        date_parts = (item.get("issued") or {}).get("date-parts") or [[None]]
        year = date_parts[0][0] if date_parts[0] else None
        authors = [a["family"] for a in item.get("author", []) if a.get("family")]
        venues = item.get("container-title") or []
        abstract = item.get("abstract")
        papers.append(
            Paper(
                title=plain_formulae(titles[0]),
                year=int(year) if year else None,
                authors=authors,
                doi=norm_doi(item.get("DOI")),
                venue=venues[0] if venues else None,
                licence=_licence(item),
                abstract=plain_formulae(abstract) if abstract else None,
                sources={NAME},
                queries={query} if query else set(),
            )
        )
    return papers, int(message.get("total-results", 0))
