"""Load the stage 1 tables into a SQLite database and run named queries on it.

Why this module exists: the CSV files in ``data/`` are easy to read and to compare
between versions, but nothing checks them. ``sql/schema.sql`` states what a valid row
is (types, keys, CHECK constraints), and loading the CSV files into that schema makes
the database refuse any row that breaks a rule. The questions asked of the data are
then written once, in ``sql/queries.sql``, and can be read without knowing Python.

SQLite needs no server: the database is one file, and Python reads it with the
``sqlite3`` module of its standard library.

    python -m kgr.db                 build data/kagome.db and print every query
    python -m kgr.db --query signal_funnel
"""
from __future__ import annotations

import argparse
import csv
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "sql" / "schema.sql"
QUERIES = ROOT / "sql" / "queries.sql"

_NAME = re.compile(r"^-- name:\s*(\w+)\s*$", re.MULTILINE)


def _blank_to_none(value: str) -> str | None:
    """An empty CSV cell means "not known", which SQL writes as NULL."""
    value = value.strip()
    return value if value else None


def _flag(value: str) -> int:
    """The CSV files write booleans as the words True and False."""
    if value not in ("True", "False"):
        raise ValueError(f"expected True or False, got {value!r}")
    return 1 if value == "True" else 0


def _items(cell: str) -> list[str]:
    """Split a semicolon-separated cell into its items, dropping blanks."""
    return [item.strip() for item in cell.split(";") if item.strip()]


def build(papers_csv: Path, signals_csv: Path, database: Path | str = ":memory:") -> sqlite3.Connection:
    """Create the database from the two CSV files and return the open connection.

    Everything is loaded in one transaction, so a row that breaks a constraint leaves
    no half-filled database behind: the error is raised and nothing is kept.
    """
    if database != ":memory:":
        Path(database).unlink(missing_ok=True)
    connection = sqlite3.connect(database)
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))
    connection.execute("PRAGMA foreign_keys = ON")

    with connection:  # one transaction: commit at the end, roll back on any error
        with open(papers_csv, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                connection.execute(
                    "INSERT INTO paper VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        row["paper_id"],
                        _blank_to_none(row["doi"]),
                        _blank_to_none(row["arxiv_id"]),
                        row["title"],
                        _blank_to_none(row["year"]),
                        _blank_to_none(row["first_author"]),
                        row["n_authors"],
                        _blank_to_none(row["venue"]),
                        _blank_to_none(row["licence"]),
                        _flag(row["compound_in_title"]),
                    ),
                )
                for table, column in (
                    ("paper_source", "sources"),
                    ("paper_compound", "compounds"),
                    ("paper_growth_term", "growth_terms"),
                ):
                    connection.executemany(
                        f"INSERT INTO {table} VALUES (?, ?)",
                        [(row["paper_id"], item) for item in _items(row[column])],
                    )

        with open(signals_csv, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                connection.execute(
                    "INSERT INTO fulltext_signal VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        row["paper_id"],
                        _blank_to_none(row["licence"]),
                        row["status"],
                        row["text_chars"],
                        _flag(row["has_growth_paragraph"]),
                        _flag(row["cites_elsewhere"]),
                        _flag(row["gives_rate"]),
                        _blank_to_none(row["max_temperature"]),
                        _flag(row["has_numeric_size"]),
                        _blank_to_none(row["largest_size_mm"]),
                    ),
                )
                connection.executemany(
                    "INSERT INTO signal_rate VALUES (?, ?, ?)",
                    [
                        (row["paper_id"], position, rate)
                        for position, rate in enumerate(_items(row["rates_per_h"]), start=1)
                    ],
                )
    return connection


def load_queries(path: Path = QUERIES) -> dict[str, str]:
    """Read ``-- name: x`` blocks from the query file into a dictionary."""
    text = path.read_text(encoding="utf-8")
    marks = list(_NAME.finditer(text))
    queries = {}
    for mark, following in zip(marks, marks[1:] + [None]):
        end = following.start() if following else len(text)
        queries[mark.group(1)] = text[mark.end():end].strip()
    return queries


def run_query(connection: sqlite3.Connection, name: str) -> tuple[list[str], list[tuple]]:
    """Run one named query and return its column names and its rows."""
    cursor = connection.execute(load_queries()[name])
    return [column[0] for column in cursor.description], cursor.fetchall()


def _print_table(columns: list[str], rows: list[tuple]) -> None:
    cells = [columns] + [["" if value is None else str(value) for value in row] for row in rows]
    widths = [max(len(line[i]) for line in cells) for i in range(len(columns))]
    for number, line in enumerate(cells):
        print("  ".join(cell.ljust(width) for cell, width in zip(line, widths)))
        if number == 0:
            print("  ".join("-" * width for width in widths))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--papers", type=Path, default=ROOT / "data" / "papers.csv")
    parser.add_argument("--signals", type=Path, default=ROOT / "data" / "fulltext_signals.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "kagome.db")
    parser.add_argument("--query", help="run only this named query")
    arguments = parser.parse_args(argv)

    connection = build(arguments.papers, arguments.signals, arguments.out)
    names = [arguments.query] if arguments.query else list(load_queries())
    for name in names:
        print(f"\n{name}")
        _print_table(*run_query(connection, name))
    connection.close()
    print(f"\nwrote {arguments.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
