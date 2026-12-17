"""Semantic Scholar: an index that already links preprints to journal versions.

Its value for this project is the `externalIds` field, which often holds both
the DOI and the arXiv number of one paper. That is direct evidence that two
records are the same paper, which is stronger than a matching title.

Without an API key every anonymous user shares one allowance, so the service
often answers 429. `http.Fetcher` waits and retries, and the cache means a
successful answer is never asked for twice.

API reference: https://api.semanticscholar.org/api-docs/graph
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from ..models import Paper
from ..normalise import norm_arxiv_id, norm_doi, plain_formulae

NAME = "semanticscholar"
_FIELDS = "title,year,authors,externalIds,venue,abstract"


def build_url(query: str, rows: int = 50, offset: int = 0) -> str:
    params = {"query": query, "limit": rows, "offset": offset, "fields": _FIELDS}
    return "https://api.semanticscholar.org/graph/v1/paper/search?" + urlencode(params)


def parse(body: bytes, query: str = "") -> tuple[list[Paper], int]:
    payload = json.loads(body)
    papers = []
    for item in payload.get("data") or []:
        if not item.get("title"):
            continue
        ids = item.get("externalIds") or {}
        doi = norm_doi(ids.get("DOI"))
        # Semantic Scholar gives arXiv-only papers a DOI of the form
        # 10.48550/arXiv.<number>. It is the preprint's own DOI, not a
        # journal's, so it is dropped to stop it hiding the journal version.
        if doi and doi.startswith("10.48550/arxiv."):
            doi = None
        names = [a.get("name") or "" for a in item.get("authors") or []]
        abstract = item.get("abstract")
        papers.append(
            Paper(
                title=plain_formulae(item["title"]),
                year=item.get("year"),
                authors=[n.split()[-1] for n in names if n.split()],
                doi=doi,
                arxiv_id=norm_arxiv_id(ids.get("ArXiv")),
                venue=item.get("venue") or None,
                abstract=plain_formulae(abstract) if abstract else None,
                sources={NAME},
                queries={query} if query else set(),
            )
        )
    return papers, int(payload.get("total", 0))
