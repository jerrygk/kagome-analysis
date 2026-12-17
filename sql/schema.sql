-- The paper list of stage 1 as a relational database (SQLite).
--
-- Why a database as well as the CSV files: a CSV file accepts anything. Here every
-- column has a type, every table has a key, and CHECK constraints refuse a row that
-- cannot be right (a year of 1021, a size of zero, a paper counted twice). Loading the
-- tables is therefore itself a test of them.
--
-- The CSV files hold lists inside one cell, separated by semicolons ("crossref;arxiv").
-- A relational table holds one fact per row, so each such list becomes its own table
-- with one row per item. This is what "first normal form" means.

PRAGMA foreign_keys = ON;

-- One row per candidate paper.
CREATE TABLE paper (
    paper_id          TEXT PRIMARY KEY,
    doi               TEXT UNIQUE,
    arxiv_id          TEXT UNIQUE,
    title             TEXT NOT NULL CHECK (length(title) > 0),
    year              INTEGER CHECK (year BETWEEN 2015 AND 2030),
    first_author      TEXT,
    n_authors         INTEGER NOT NULL CHECK (n_authors >= 0),
    venue             TEXT,
    licence           TEXT,
    compound_in_title INTEGER NOT NULL CHECK (compound_in_title IN (0, 1))
    -- A rule that every paper has a DOI or an arXiv number was tried here as a CHECK.
    -- The database then refused one row of the 677: a record that one search service
    -- returned with a title and no identifier. A CHECK is for what cannot be true; a
    -- missing identifier is a gap to report, so it is reported by the view below.
);

-- Which service found the paper. A paper found by three services has three rows.
CREATE TABLE paper_source (
    paper_id TEXT NOT NULL REFERENCES paper (paper_id),
    source   TEXT NOT NULL CHECK (source IN ('crossref', 'arxiv', 'semanticscholar', 'openalex')),
    PRIMARY KEY (paper_id, source)
);

-- Which compound families the title or abstract names.
CREATE TABLE paper_compound (
    paper_id TEXT NOT NULL REFERENCES paper (paper_id),
    family   TEXT NOT NULL CHECK (family IN ('AV3Sb5', 'AV3Sb5-doped', 'CsCr3Sb5', 'ATi3Bi5')),
    PRIMARY KEY (paper_id, family)
);

-- Words about crystal growth seen in the title or abstract.
CREATE TABLE paper_growth_term (
    paper_id TEXT NOT NULL REFERENCES paper (paper_id),
    term     TEXT NOT NULL,
    PRIMARY KEY (paper_id, term)
);

-- What the patterns of stage 1 saw in the full text of a preprint.
-- These are crude signals from regular expressions, not extracted recipes.
CREATE TABLE fulltext_signal (
    paper_id             TEXT PRIMARY KEY REFERENCES paper (paper_id),
    licence              TEXT,
    status               TEXT NOT NULL,
    text_chars           INTEGER NOT NULL CHECK (text_chars >= 0),
    has_growth_paragraph INTEGER NOT NULL CHECK (has_growth_paragraph IN (0, 1)),
    cites_elsewhere      INTEGER NOT NULL CHECK (cites_elsewhere IN (0, 1)),
    gives_rate           INTEGER NOT NULL CHECK (gives_rate IN (0, 1)),
    max_temperature      REAL CHECK (max_temperature > 0),
    has_numeric_size     INTEGER NOT NULL CHECK (has_numeric_size IN (0, 1)),
    largest_size_mm      REAL CHECK (largest_size_mm > 0),
    -- a paper cannot hand its recipe to another paper without mentioning growth at all
    CHECK (cites_elsewhere <= has_growth_paragraph),
    -- a size in millimetres is recorded exactly when the flag says so
    CHECK ((largest_size_mm IS NOT NULL) = (has_numeric_size = 1))
);

-- Heating or cooling rates read near a growth mention, in the unit per hour.
-- The pattern cannot tell a heating ramp from a cooling ramp, so neither can this table.
CREATE TABLE signal_rate (
    paper_id   TEXT NOT NULL REFERENCES fulltext_signal (paper_id),
    position   INTEGER NOT NULL CHECK (position >= 1),
    rate_per_h REAL NOT NULL CHECK (rate_per_h > 0),
    PRIMARY KEY (paper_id, position)
);

-- A view is a saved query that behaves like a table. This one answers, for each paper,
-- by which of the two independent routes it was found: keyword search (Crossref, arXiv,
-- Semantic Scholar) or citation chasing (OpenAlex).
CREATE VIEW paper_route AS
SELECT
    p.paper_id,
    MAX(s.source IN ('crossref', 'arxiv', 'semanticscholar')) AS by_search,
    MAX(s.source = 'openalex')                                AS by_citation
FROM paper AS p
JOIN paper_source AS s USING (paper_id)
GROUP BY p.paper_id;

-- Papers that cannot be found again from this table alone, because they carry neither
-- a DOI nor an arXiv number. The aim is for this view to be empty.
CREATE VIEW paper_without_identifier AS
SELECT paper_id, title, year, first_author
FROM paper
WHERE doi IS NULL AND arxiv_id IS NULL;
