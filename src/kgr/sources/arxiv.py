"""arXiv: the preprint server where almost every kagome paper appears first.

arXiv matters here for two reasons. Its full text is free to read, which
makes it the main source of text for stage 2, and it lists a preprint's DOI
once the authors add it, which is the link that joins a preprint to its
journal version.

The search answers in Atom, an XML format. The licence of a preprint is not
in the search answer, so it is read separately from arXiv's OAI-PMH service
(`oai_url` and `parse_oai_licence`).

API reference: https://info.arxiv.org/help/api/user-manual.html
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import urlencode

from ..models import Paper
from ..normalise import norm_arxiv_id, norm_doi, plain_formulae

NAME = "arxiv"
_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "os": "http://a9.com/-/spec/opensearch/1.1/",
}


def build_url(query: str, rows: int = 50, offset: int = 0) -> str:
    """`query` uses arXiv's own syntax, for example ``all:CsV3Sb5``."""
    params = {
        "search_query": query,
        "start": offset,
        "max_results": rows,
        "sortBy": "submittedDate",
        "sortOrder": "ascending",
    }
    return "https://export.arxiv.org/api/query?" + urlencode(params)


def _text(node: ET.Element, path: str) -> str | None:
    found = node.find(path, _NS)
    return found.text.strip() if found is not None and found.text else None


def parse(body: bytes, query: str = "") -> tuple[list[Paper], int]:
    root = ET.fromstring(body)
    total = int(_text(root, "os:totalResults") or 0)
    papers = []
    for entry in root.findall("atom:entry", _NS):
        title = _text(entry, "atom:title")
        arxiv_id = norm_arxiv_id(_text(entry, "atom:id"))
        if not title or not arxiv_id:
            continue
        published = _text(entry, "atom:published") or ""
        names = [_text(a, "atom:name") or "" for a in entry.findall("atom:author", _NS)]
        summary = _text(entry, "atom:summary")
        papers.append(
            Paper(
                title=plain_formulae(title),
                year=int(published[:4]) if published[:4].isdigit() else None,
                # arXiv gives "Given Family"; the family name is the last word.
                authors=[n.split()[-1] for n in names if n.split()],
                doi=norm_doi(_text(entry, "arxiv:doi")),
                arxiv_id=arxiv_id,
                venue=_text(entry, "arxiv:journal_ref"),
                language="en",
                abstract=plain_formulae(summary) if summary else None,
                sources={NAME},
                queries={query} if query else set(),
            )
        )
    return papers, total


def oai_url(arxiv_id: str) -> str:
    params = {
        "verb": "GetRecord",
        "identifier": f"oai:arXiv.org:{arxiv_id}",
        "metadataPrefix": "arXiv",
    }
    return "https://oaipmh.arxiv.org/oai?" + urlencode(params)


def parse_oai_licence(body: bytes) -> str | None:
    """Return the licence URL from an OAI-PMH record, or None."""
    root = ET.fromstring(body)
    for node in root.iter():
        if node.tag.endswith("}license") and node.text:
            return node.text.strip()
    return None


def pdf_url(arxiv_id: str) -> str:
    return f"https://arxiv.org/pdf/{arxiv_id}"
