"""The text step, with a fake downloader and a fake PDF converter."""

import csv

import pytest

from kgr import texts
from kgr.http import FetchError

ROW = {"paper_id": "arxiv:2101.00001", "arxiv_id": "2101.00001", "year": "2021", "compounds": "AV3Sb5"}
RECIPE = (
    "Filler sentence about the measurements that were made. " * 60
    + "Crystals were grown by the self-flux method and cooled at 2 °C/h to 600 °C. "
    "Plates up to 3 mm were obtained."
)
OAI = (
    b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><GetRecord><record><metadata>'
    b'<arXiv xmlns="http://arxiv.org/OAI/arXiv/"><license>http://creativecommons.org/licenses/by/4.0/</license>'
    b"</arXiv></metadata></record></GetRecord></OAI-PMH>"
)


class Fake:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def get(self, url, suffix=".bin"):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def converter(monkeypatch):
    """Stand in for pdftotext: the 'PDF' bytes are simply decoded."""
    seen = []

    def fake(pdf):
        seen.append(pdf)
        return pdf.read_bytes().decode()

    monkeypatch.setattr(texts, "pdf_to_text", fake)
    return seen


def test_text_is_extracted_cached_and_the_pdf_removed(tmp_path, converter):
    pdfs = Fake(RECIPE.encode())
    result = texts.process(ROW, tmp_path / "text", Fake(OAI), pdfs)

    assert result["status"] == "ok"
    assert result["licence"] == "http://creativecommons.org/licenses/by/4.0/"
    assert result["gives_rate"] and result["rates_per_h"] == "2"
    assert result["largest_size_mm"] == 3.0
    assert (tmp_path / "text" / "2101.00001.txt").read_text(encoding="utf-8") == RECIPE
    assert not converter[0].exists()  # the temporary PDF is gone
    assert not list(tmp_path.rglob("*.pdf"))


def test_cached_text_is_not_downloaded_again(tmp_path, converter):
    pdfs = Fake(RECIPE.encode())
    texts.process(ROW, tmp_path / "text", Fake(OAI), pdfs)
    texts.process(ROW, tmp_path / "text", Fake(OAI), pdfs)
    assert pdfs.calls == 1


def test_failed_download_becomes_a_status_not_a_crash(tmp_path, converter):
    result = texts.process(ROW, tmp_path / "text", Fake(OAI), Fake(FetchError("HTTP 404")))
    assert result["status"] == "download_failed"
    assert result["text_chars"] == 0 and result["has_growth_paragraph"] is False
    assert result["licence"]  # the licence was still read


def test_missing_licence_record_is_reported(tmp_path, converter):
    result = texts.process(ROW, tmp_path / "text", Fake(FetchError("down")), Fake(RECIPE.encode()))
    assert result["status"] == "no_licence_record" and result["licence"] == ""
    assert result["gives_rate"]  # the text was still read


def test_nearly_empty_text_is_flagged(tmp_path, converter):
    result = texts.process(ROW, tmp_path / "text", Fake(OAI), Fake(b"scanned pages"))
    assert result["status"] == "text_too_short"


def test_main_writes_one_row_per_preprint_and_no_text(tmp_path, converter, monkeypatch):
    papers = tmp_path / "papers.csv"
    with papers.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ROW))
        writer.writeheader()
        writer.writerow(ROW)
        writer.writerow({**ROW, "paper_id": "doi:10.1/x", "arxiv_id": ""})  # journal only: skipped
        writer.writerow({**ROW, "paper_id": "arxiv:2202.00002", "arxiv_id": "2202.00002"})
    monkeypatch.setattr(texts, "Fetcher", lambda cache: Fake(OAI) if cache else Fake(RECIPE.encode()))
    out = tmp_path / "signals.csv"
    assert texts.main(["--papers", str(papers), "--out", str(out), "--cache", str(tmp_path / "c")]) == 0

    with out.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["arxiv_id"] for r in rows] == ["2101.00001", "2202.00002"]
    assert set(rows[0]) == set(texts.COLUMNS)
    assert "Filler sentence" not in out.read_text(encoding="utf-8")


def test_main_site_is_tried_when_the_mirror_refuses(tmp_path, converter):
    class MirrorRefuses:
        urls = []

        def get(self, url, suffix=".bin"):
            self.urls.append(url)
            if "export.arxiv.org" in url:
                raise FetchError("HTTP 406")
            return RECIPE.encode()

    pdfs = MirrorRefuses()
    result = texts.process(ROW, tmp_path / "text", Fake(OAI), pdfs)
    assert result["status"] == "ok"
    assert pdfs.urls == ["https://export.arxiv.org/pdf/2101.00001", "https://arxiv.org/pdf/2101.00001"]
