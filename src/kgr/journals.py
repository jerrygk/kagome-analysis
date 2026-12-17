"""Open journal texts for the candidate papers that have no arXiv preprint.

Why this module exists: the run of 11 December 2026 read only arXiv preprints,
which left out the 167 candidates that exist only as journal papers. Forty-two of
them carry an open (Creative Commons) licence, which means their text may be read
and facts taken from it. This module fetches those texts by two open routes and
turns each into plain text in the same shape as a preprint's text, so that the
passage cutter (``kgr.passages``) and the reader treat them exactly alike.

* Europe PMC holds the full text of many open journal papers as JATS XML. The
  XML is turned into text with every citation written as ``[n]`` and the
  reference list as ``[n] entry`` lines, which is the form ``kgr.passages``
  needs to attach the entries that a growth passage cites.
* Research Square preprints (DOI prefix 10.21203) are served as PDF.
* Springer Nature's open journals (DOI prefix 10.1038) are read from the
  article's HTML page, which needs a cookie set on the first visit, so these
  are fetched by curl with a cookie jar. Citations and the reference list are
  written in the same ``[n]`` form.

A paper that no route reaches is listed with its status, so that the run states
exactly what it covers. On 13 December 2026 seven such papers were then opened in a
web browser and their visible text saved beside the others, with its own
``browser_manifest.csv``. That text loses sub- and superscripts.

    python -m kgr.journals    write _private/cache/journal_text/<key>.txt and manifest.csv

The key of a journal paper is ``doi_`` followed by its DOI with ``/`` replaced by
``_``. It stands where an arXiv number stands in the rest of the pipeline.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import subprocess
import tempfile
import urllib.error
from html.parser import HTMLParser
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from .fulltext import pdf_to_text
from .http import USER_AGENT, Fetcher, FetchError

ROOT = Path(__file__).resolve().parents[2]
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
KEY_PREFIX = "doi_"
MANIFEST_COLUMNS = ["key", "doi", "venue", "licence", "route", "status", "text_chars"]


def is_open_licence(licence: str) -> bool:
    """True for a Creative Commons licence, written as a URL or as a short name."""
    value = (licence or "").strip().lower()
    return "creativecommons.org" in value or value.startswith("cc-") or value.startswith("cc by") or value == "cc0"


def key_of(doi: str) -> str:
    return KEY_PREFIX + doi.strip().lower().replace("/", "_")


def is_journal_key(key: str) -> bool:
    return key.startswith(KEY_PREFIX)


def doi_of(key: str) -> str:
    return key[len(KEY_PREFIX):].replace("_", "/", 1) if is_journal_key(key) else ""


def researchsquare_pdf(doi: str) -> str | None:
    """PDF address of a Research Square preprint, from its DOI, or None."""
    match = re.fullmatch(r"10\.21203/rs\.3\.(rs-\d+)/(v\d+)", doi.strip(), re.I)
    return f"https://www.researchsquare.com/article/{match.group(1)}/{match.group(2)}.pdf" if match else None


def _json(fetcher: Fetcher, url: str, tries: int = 3) -> dict:
    """A JSON answer, asked again when the body arrives empty or cut short."""
    for attempt in range(tries):
        body = fetcher.get(url, suffix=".json")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            path = fetcher._cache_path(url, ".json")
            if path is not None and path.exists():
                path.unlink()  # never keep a broken answer in the cache
    raise FetchError(f"no valid JSON from {url}")


def europepmc_pmcid(doi: str, fetcher: Fetcher) -> str | None:
    """The PMC number of an open paper in Europe PMC, or None."""
    query = urllib.parse.quote(f'DOI:"{doi}"')
    data = _json(fetcher, f"{EPMC}/search?query={query}&format=json&resultType=core")
    for result in data.get("resultList", {}).get("result", []):
        if result.get("doi", "").lower() == doi.lower() and result.get("pmcid") and result.get("inEPMC") == "Y":
            return result["pmcid"]
    return None


def _text(element: ET.Element | None) -> str:
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def jats_to_text(xml: bytes) -> str:
    """Body and reference list of a JATS article as plain text.

    Citations become ``[n]`` using the label of the entry they point to, and the
    reference list becomes one ``[n] entry`` line per entry, numbered from 1 in
    the order printed when the entries carry no label.
    """
    root = ET.fromstring(xml)
    refs = root.findall(".//ref-list//ref")
    number_of: dict[str, str] = {}
    lines = []
    for position, ref in enumerate(refs, start=1):
        label = _text(ref.find("label")).strip(". []") or str(position)
        number_of[ref.get("id", "")] = label
        citation = ref.find("mixed-citation")
        if citation is None:
            citation = ref.find("element-citation")
        if citation is None:
            citation = ref.find("citation")
        lines.append(f"[{label}] {_text(citation)}")
    body = root.find(".//body")
    if body is None:
        return ""
    for xref in body.iter("xref"):
        if xref.get("ref-type") == "bibr":
            labels = [number_of.get(rid, "") for rid in (xref.get("rid") or "").split()]
            labels = [x for x in labels if x]
            if labels:
                for child in list(xref):
                    xref.remove(child)
                xref.text = "[" + ",".join(labels) + "]"  # the tail text after it is kept as it is
    paragraphs = []
    for element in body.iter():
        if element.tag == "title":
            paragraphs.append("\n" + _text(element))
        elif element.tag == "p":
            paragraphs.append(_text(element))
    text = "\n\n".join(p for p in paragraphs if p.strip())
    if lines:
        text += "\n\nReferences\n" + "\n".join(lines)
    return text


class _Text(HTMLParser):
    """Visible text of an HTML fragment, with a blank line after each block."""

    BLOCKS = {"p", "h1", "h2", "h3", "h4", "li", "div", "section", "figcaption", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _visible(fragment: str) -> str:
    parser = _Text()
    parser.feed(fragment)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n(\s*\n)+", "\n\n", text).strip()


def nature_text(page: str) -> str:
    """Body and reference list of a Springer Nature article page as plain text."""
    page = re.sub(r'<a[^>]*href="[^"]*#ref-CR(\d+)"[^>]*>.*?</a>', lambda m: f"[{m.group(1)}]", page, flags=re.S)
    references = [f"[{n}] " + " ".join(html.unescape(re.sub(r"<[^>]+>", " ", body)).split())
                  for n, body in re.findall(r'<p class="c-article-references__text" id="ref-CR(\d+)">(.*?)</p>',
                                            page, flags=re.S)]
    start = page.find('class="c-article-body"')
    end = page.find('aria-labelledby="Bib1"')
    if start < 0:
        return ""
    body = _visible(page[start:end if end > start else len(page)].split(">", 1)[1])
    return body + ("\n\nReferences\n" + "\n".join(references) if references else "")


def cookie_curl_opener():
    """An opener for ``Fetcher`` that keeps cookies between requests, for pages that set one first."""
    folder = tempfile.mkdtemp(prefix="kgr-cookies-")
    jar = str(Path(folder) / "jar.txt")

    def opener(url: str, timeout: float) -> bytes:
        with tempfile.TemporaryDirectory() as work:
            body = Path(work) / "body"
            command = ["curl", "-sS", "-L", "--compressed", "-A", USER_AGENT, "-c", jar, "-b", jar,
                       "--max-time", str(int(max(timeout, 1) * 4)), "-o", str(body), "-w", "%{http_code}", url]
            done = subprocess.run(command, capture_output=True, text=True)
            if done.returncode != 0:
                raise urllib.error.URLError(done.stderr.strip() or f"curl exit {done.returncode}")
            status = int(done.stdout.strip() or 0)
            if status >= 400:
                raise urllib.error.HTTPError(url, status, "error", None, None)
            return body.read_bytes()

    return opener


def fetch(row: dict, fetcher: Fetcher, text_dir: Path, page_fetcher: Fetcher | None = None) -> dict:
    """Fetch one paper's open text and return its manifest row."""
    doi, key = row["doi"], key_of(row["doi"])
    out = {"key": key, "doi": doi, "venue": row.get("venue", ""), "licence": row.get("licence", ""),
           "route": "", "status": "", "text_chars": "0"}
    path = text_dir / f"{key}.txt"
    if path.exists():
        text = path.read_text(encoding="utf-8")
        out.update(route="cache", status="ok", text_chars=str(len(text)))
        return out
    text = ""
    try:
        pdf_url = researchsquare_pdf(doi)
        if pdf_url:
            out["route"] = "researchsquare_pdf"
            pdf_bytes = fetcher.get(pdf_url, suffix=".pdf")
            with tempfile.TemporaryDirectory() as folder:
                pdf = Path(folder) / "paper.pdf"
                pdf.write_bytes(pdf_bytes)
                text = pdf_to_text(pdf)
        elif doi.lower().startswith("10.1038/") and page_fetcher is not None:
            out["route"] = "nature_html"
            suffix = doi.split("/", 1)[1]
            text = nature_text(page_fetcher.get(f"https://www.nature.com/articles/{suffix}", suffix=".html")
                               .decode("utf-8", errors="replace"))
            if len(text) < 2000:  # an open paper may also sit in Europe PMC
                pmcid = europepmc_pmcid(doi, fetcher)
                if pmcid:
                    out["route"] = f"europepmc:{pmcid}"
                    text = jats_to_text(fetcher.get(f"{EPMC}/{pmcid}/fullTextXML", suffix=".xml"))
        else:
            pmcid = europepmc_pmcid(doi, fetcher)
            if pmcid:
                out["route"] = f"europepmc:{pmcid}"
                text = jats_to_text(fetcher.get(f"{EPMC}/{pmcid}/fullTextXML", suffix=".xml"))
            else:
                out.update(route="none", status="no open route")
                return out
    except (FetchError, ET.ParseError) as error:
        out["status"] = f"failed: {str(error)[:80]}"
        return out
    if len(text) < 2000:
        out.update(status="text too short", text_chars=str(len(text)))
        return out
    text_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    out.update(status="ok", text_chars=str(len(text)))
    return out


def candidates(papers_csv: Path) -> list[dict]:
    """Candidate papers with no arXiv preprint, a DOI and an open licence."""
    with Path(papers_csv).open(newline="", encoding="utf-8") as handle:
        return [r for r in csv.DictReader(handle)
                if not r["arxiv_id"] and r["doi"] and is_open_licence(r["licence"])]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--papers", type=Path, default=ROOT / "data" / "papers.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "_private" / "cache" / "journal_text")
    parser.add_argument("--cache", type=Path, default=ROOT / "_private" / "cache" / "http")
    arguments = parser.parse_args(argv)
    fetcher = Fetcher(arguments.cache)
    pages = Fetcher(arguments.cache, opener=cookie_curl_opener())
    rows = [fetch(row, fetcher, arguments.out, pages) for row in candidates(arguments.papers)]
    arguments.out.mkdir(parents=True, exist_ok=True)
    with (arguments.out / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    ok = sum(1 for r in rows if r["status"] == "ok")
    print(f"{len(rows)} open journal papers, {ok} with text, {len(rows) - ok} without")
    for r in rows:
        if r["status"] != "ok":
            print(f"  {r['doi']}: {r['status']} ({r['venue']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
