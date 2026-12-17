"""Stage 1 from the command line: search, chase citations, merge, screen.

    python -m kgr.collect                       # the full run
    python -m kgr.collect --rows 40 --pages 1 --no-citations   # a quick sample

Papers are found in two independent ways. Keyword searches ask three
services for each compound by name. Citation chasing asks OpenAlex for every
paper that cites one of a few anchor papers, which finds papers whose title
and abstract name no compound. The two lists are merged, and a paper is kept
when its title or abstract names a target compound.

The table holds bibliographic facts only (title, year, identifiers, licence).
Abstracts are used for screening and are not written out.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from .http import Fetcher, FetchError
from .merge import merge
from .models import Paper
from .screen import screen
from .sources import arxiv, crossref, openalex, semanticscholar

# The same compounds, phrased for each service. arXiv searches metadata as
# typed by authors, so a formula written in TeX ("CsV$_3$Sb$_5$") is found by
# its pieces and not by the plain string; both forms are asked for.
QUERIES: dict[str, list[str]] = {
    # Crossref stores many titles as "CsV<sub>3</sub>Sb<sub>5</sub>", which its
    # search reads as the separate words "CsV 3 Sb 5". Both spellings are
    # asked for. Crossref ranks by relevance and matches any word, so its
    # "total" is not a count of relevant papers; only the top rows are taken.
    "crossref": [
        "CsV3Sb5", "CsV 3 Sb 5 kagome single crystal",
        "KV3Sb5", "KV 3 Sb 5 kagome",
        "RbV3Sb5", "RbV 3 Sb 5 kagome",
        "AV3Sb5 kagome", "AV 3 Sb 5 kagome",
        "CsCr3Sb5", "CsCr 3 Sb 5 kagome",
        "CsTi3Bi5", "CsTi 3 Bi 5 kagome",
    ],
    "arxiv": [
        'all:CsV3Sb5 OR all:"CsV$_3$Sb$_5$"',
        'all:KV3Sb5 OR all:"KV$_3$Sb$_5$"',
        'all:RbV3Sb5 OR all:"RbV$_3$Sb$_5$"',
        'all:AV3Sb5 OR all:"AV$_3$Sb$_5$"',
        'all:CsCr3Sb5 OR all:"CsCr$_3$Sb$_5$"',
        'all:CsTi3Bi5 OR all:"CsTi$_3$Bi$_5$"',
        # Two wide nets. Most of what they catch names no target compound and
        # is dropped by the screen; they exist to catch unusual spellings.
        'all:"kagome superconductor"',
        'all:"kagome metal"',
    ],
    "semanticscholar": ["CsV3Sb5 single crystal", "CsCr3Sb5", "KV3Sb5", "RbV3Sb5"],
}
SERVICES = {"crossref": crossref, "arxiv": arxiv, "semanticscholar": semanticscholar}

COLUMNS = [
    "paper_id", "doi", "arxiv_id", "title", "year", "first_author", "n_authors",
    "venue", "licence", "sources", "compounds", "compound_in_title", "growth_terms",
]


# The most results taken per query. Crossref and Semantic Scholar rank by
# relevance, so what lies beyond the first few hundred is noise, and the
# papers that matter there are found again by citation chasing. arXiv returns
# exact matches, so all of them are taken.
MAX_PER_QUERY = {"crossref": 200, "arxiv": 3000, "semanticscholar": 200}

# Papers that nearly every experimental paper on these compounds cites.
ANCHOR_DOIS = [
    "10.1103/physrevmaterials.3.094407",  # Ortiz 2019, discovery of AV3Sb5
    "10.1103/physrevlett.125.247002",  # Ortiz 2020, CsV3Sb5 superconductivity
    "10.1038/s41586-024-07761-x",  # Liu 2024, CsCr3Sb5
]


def search_all(
    fetcher: Fetcher, rows: int, pages: int | None = None, log=print
) -> tuple[list[Paper], list[dict]]:
    """Run every query, page by page, and return the hits with a report.

    `pages` limits the pages fetched per query (None means: until the
    service has no more, or the per-service cap is reached).
    """
    hits: list[Paper] = []
    report = []
    for name, service in SERVICES.items():
        for query in QUERIES[name]:
            fetched, total, page = 0, None, 0
            try:
                while pages is None or page < pages:
                    url = service.build_url(query, rows=rows, offset=page * rows)
                    papers, total = service.parse(fetcher.get(url, suffix=".txt"), query=query)
                    hits += papers
                    fetched += len(papers)
                    page += 1
                    if not papers or page * rows >= min(total, MAX_PER_QUERY[name]):
                        break
            except FetchError as error:
                log(f"  {name:16s} {query!r}: FAILED after {fetched} ({error})")
                report.append({"service": name, "query": query, "total": total, "fetched": fetched, "failed": True})
                continue
            log(f"  {name:16s} {query!r}: {fetched} of {total}")
            report.append({"service": name, "query": query, "total": total, "fetched": fetched, "failed": False})
    return hits, report


def chase_citations(
    fetcher: Fetcher, anchor_dois: list[str] = ANCHOR_DOIS, log=print
) -> tuple[list[Paper], list[dict]]:
    """Return every paper that cites an anchor paper, according to OpenAlex."""
    work_ids, report = [], []
    for doi in anchor_dois:
        try:
            work_id, cited_by = openalex.parse_work_id(fetcher.get(openalex.work_url(doi), suffix=".json"))
        except FetchError as error:
            log(f"  openalex         anchor {doi}: FAILED ({error})")
            continue
        work_ids.append(work_id)
        log(f"  openalex         anchor {doi}: cited by {cited_by}")
        report.append({"service": "openalex", "query": f"anchor {doi}", "total": cited_by, "fetched": 0, "failed": False})
    hits: list[Paper] = []
    if not work_ids:
        return hits, report
    query, page, total = "cites an anchor paper", 1, None
    try:
        while True:
            body = fetcher.get(openalex.build_cites_url(work_ids, page=page), suffix=".json")
            papers, total = openalex.parse(body, query=query)
            hits += papers
            if page * openalex.PER_PAGE >= total:
                break
            page += 1
    except FetchError as error:
        log(f"  openalex         citing papers: FAILED after {len(hits)} ({error})")
        report.append({"service": "openalex", "query": query, "total": total, "fetched": len(hits), "failed": True})
        return hits, report
    log(f"  openalex         citing papers: {len(hits)} of {total}")
    report.append({"service": "openalex", "query": query, "total": total, "fetched": len(hits), "failed": False})
    return hits, report


def to_row(paper: Paper) -> dict:
    verdict = screen(paper)
    return {
        "paper_id": paper.paper_id,
        "doi": paper.doi or "",
        "arxiv_id": paper.arxiv_id or "",
        "title": paper.title,
        "year": paper.year or "",
        "first_author": paper.first_author or "",
        "n_authors": len(paper.authors),
        "venue": paper.venue or "",
        "licence": paper.licence or "",
        "sources": ";".join(sorted(paper.sources)),
        "compounds": ";".join(verdict["compounds"]),
        "compound_in_title": verdict["compound_in_title"],
        "growth_terms": ";".join(verdict["growth_terms"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=100, help="results per page")
    parser.add_argument("--pages", type=int, default=None, help="pages per query (default: all)")
    parser.add_argument("--no-citations", action="store_true", help="skip citation chasing")
    parser.add_argument("--out", type=Path, default=Path("data/papers.csv"))
    parser.add_argument("--cache", type=Path, default=Path("_private/cache/search"))
    args = parser.parse_args(argv)

    fetcher = Fetcher(args.cache)
    print("Searching")
    hits, report = search_all(fetcher, args.rows, args.pages)
    n_search_hits = len(hits)
    if not args.no_citations:
        print("Chasing citations")
        citing, citation_report = chase_citations(fetcher)
        hits += citing
        report += citation_report
    papers = merge(hits)
    candidates = [p for p in papers if screen(p)["candidate"]]
    candidates.sort(key=lambda p: (p.year or 9999, p.title))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(to_row(p) for p in candidates)

    search_services = set(SERVICES)
    by_search = sum(1 for p in candidates if p.sources & search_services)
    by_citation = sum(1 for p in candidates if openalex.NAME in p.sources)
    summary = {
        "raw_hits": len(hits),
        "raw_hits_search": n_search_hits,
        "raw_hits_citation": len(hits) - n_search_hits,
        "after_merge": len(papers),
        "candidates": len(candidates),
        "candidates_found_by_search": by_search,
        "candidates_found_by_citation": by_citation,
        "candidates_found_by_both": sum(
            1 for p in candidates if p.sources & search_services and openalex.NAME in p.sources
        ),
        "with_doi_and_arxiv": sum(1 for p in candidates if p.doi and p.arxiv_id),
        "with_arxiv": sum(1 for p in candidates if p.arxiv_id),
        # Papers dropped by the screen that had no abstract, so that only their
        # title could be checked. Some of them may belong in the table.
        "screened_out_on_title_alone": sum(
            1 for p in papers if not p.abstract and not screen(p)["candidate"]
        ),
        "screened_out_on_title_alone_citing_an_anchor": sum(
            1 for p in papers
            if not p.abstract and not screen(p)["candidate"] and openalex.NAME in p.sources
        ),
        "network_requests": fetcher.n_network,
        "cache_hits": fetcher.n_cached,
        "queries": report,
    }
    args.out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(
        f"{len(hits)} raw hits -> {len(papers)} papers after merging -> "
        f"{len(candidates)} candidates, written to {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
