# The paper list as a database

`schema.sql` describes the stage 1 tables for SQLite, and `queries.sql` holds the questions asked of them. `python -m kgr.db` builds `data/kagome.db` from the CSV files in `data/` and prints the answer to every query. The database file is rebuilt from the CSV files each time and is not kept in the repository.

## Why

A CSV file accepts any row. The schema states what a valid row is, so loading the data is a test of the data:

- **Types and keys.** Each paper has one row, and a signal or a source cannot refer to a paper that is not in the list.
- **CHECK constraints.** A year outside 2015 to 2030, a crystal of size zero, a service or a compound family that does not exist: the database refuses the row, and because everything is loaded in one transaction, nothing is kept when a row is refused.
- **One fact per row.** The CSV files hold lists in one cell (`crossref;arxiv`). Each list becomes its own table, which is what makes a question such as "found by which route?" a short query.

The first rule tried, that every paper has a DOI or an arXiv number, was refused by one row of the 677: a record that one search service returned with a title and no identifier. A missing identifier is a gap and not an impossibility, so it is now reported by the view `paper_without_identifier` and the query `without_identifier`, and the gap is still open.

## The queries

| Query | What it answers | SQL it shows |
|---|---|---|
| `found_by_route` | candidates found by search, by citation chasing, by both | a view, conditional sums |
| `capture_recapture` | Chapman's estimate of the total number of papers (optimistic, see below) | a common table expression |
| `identifiers` | how many have a DOI, an arXiv number, both | `COUNT` of a nullable column |
| `without_identifier` | the gap described above | a view |
| `papers_per_year` | papers per year with a running total | a window function |
| `papers_per_family` | papers per compound family | a join table |
| `signal_funnel` | from all preprints down to those giving a rate and a size | conditional sums |
| `licence_shares` | preprints per licence with percentages | a window over the whole result |
| `slowest_rate_per_paper` | the slowest rate each paper mentions | a common table expression, grouping twice |
| `largest_crystals` | the ten largest sizes the patterns read | a join, ordering, `LIMIT` |

`tests/test_db.py` compares the results with `data/papers.summary.json` and with counts made directly from the CSV files, and checks that rows which cannot be right are refused.

The capture and recapture estimate assumes that the two routes find papers independently of each other. They do not, since a well-known paper is easier to find by either route, so the estimated total is too low and the share found that the query prints is an upper bound, not a measurement of completeness.

The signals are what regular expressions saw in the text, not extracted recipes. `largest_crystals` in particular lists whatever number stood before "mm" near a growth mention, and has not been checked by reading the papers.
