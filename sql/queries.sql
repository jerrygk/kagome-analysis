-- Named queries on the stage 1 database. Each block starts with "-- name: <name>"
-- and is run by name from Python (kgr.db.run_query) or pasted into the sqlite3 shell.
-- The tests compare each result with the numbers the Python pipeline reported.

-- name: found_by_route
-- How many candidates each route found, and how many both found.
SELECT
    COUNT(*)                     AS candidates,
    SUM(by_search)               AS by_search,
    SUM(by_citation)             AS by_citation,
    SUM(by_search * by_citation) AS by_both
FROM paper_route;

-- name: capture_recapture
-- Chapman's estimate of the total number of papers, found or not.
-- If search finds n1 papers, citation chasing finds n2, and m are found by both, then
--   N = (n1 + 1)(n2 + 1) / (m + 1) - 1.
-- The idea: the share of citation-found papers that search also found (m / n2)
-- estimates the share of all papers that search finds (n1 / N).
-- It assumes the two routes are independent, which they are not fully, so it is optimistic.
WITH counts AS (
    SELECT
        SUM(by_search)               AS n1,
        SUM(by_citation)             AS n2,
        SUM(by_search * by_citation) AS m,
        COUNT(*)                     AS found
    FROM paper_route
)
SELECT
    n1, n2, m, found,
    ROUND((n1 + 1.0) * (n2 + 1.0) / (m + 1.0) - 1.0, 1)                 AS estimated_total,
    ROUND(100.0 * found / ((n1 + 1.0) * (n2 + 1.0) / (m + 1.0) - 1.0), 1) AS percent_found
FROM counts;

-- name: identifiers
-- How many candidates have a DOI, an arXiv number, or both.
SELECT
    COUNT(*)                                       AS candidates,
    COUNT(doi)                                     AS with_doi,
    COUNT(arxiv_id)                                AS with_arxiv,
    SUM(doi IS NOT NULL AND arxiv_id IS NOT NULL)  AS with_both,
    SUM(arxiv_id IS NULL)                          AS without_preprint
FROM paper;

-- name: without_identifier
-- Gaps in the list: papers with neither a DOI nor an arXiv number.
SELECT paper_id, year, first_author FROM paper_without_identifier;

-- name: papers_per_year
-- Papers per year with a running total. SUM(...) OVER (ORDER BY year) is a window
-- function: it adds up the rows so far without collapsing them into one row.
SELECT
    year,
    COUNT(*)                            AS papers,
    SUM(COUNT(*)) OVER (ORDER BY year)  AS running_total
FROM paper
WHERE year IS NOT NULL
GROUP BY year
ORDER BY year;

-- name: papers_per_family
-- A paper that names two families is counted under both.
SELECT family, COUNT(*) AS papers
FROM paper_compound
GROUP BY family
ORDER BY papers DESC, family;

-- name: signal_funnel
-- From all preprints with text down to those that give both a rate and a size.
SELECT
    COUNT(*)                                            AS preprints_with_text,
    SUM(has_growth_paragraph)                           AS growth_paragraph,
    SUM(cites_elsewhere)                                AS cites_recipe_elsewhere,
    SUM(has_growth_paragraph = 1 AND cites_elsewhere = 0) AS growth_paragraph_own_words,
    SUM(gives_rate)                                     AS gives_rate,
    SUM(has_numeric_size)                               AS gives_size,
    SUM(gives_rate = 1 AND has_numeric_size = 1)        AS gives_both
FROM fulltext_signal;

-- name: licence_shares
-- Under which licence each preprint is offered, with its share of all preprints.
SELECT
    COALESCE(licence, 'not recorded')                          AS licence,
    COUNT(*)                                                   AS preprints,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)         AS percent
FROM fulltext_signal
GROUP BY licence
ORDER BY preprints DESC, licence;

-- name: slowest_rate_per_paper
-- The slowest rate each paper mentions, which is the best guess at its cooling rate,
-- and how many papers share that value.
WITH slowest AS (
    SELECT paper_id, MIN(rate_per_h) AS rate_per_h
    FROM signal_rate
    GROUP BY paper_id
)
SELECT rate_per_h, COUNT(*) AS papers
FROM slowest
GROUP BY rate_per_h
ORDER BY rate_per_h;

-- name: largest_crystals
-- The ten largest sizes the patterns read, with the paper they came from.
SELECT p.first_author, p.year, COALESCE(p.doi, 'arXiv:' || p.arxiv_id) AS reference,
       f.largest_size_mm
FROM fulltext_signal AS f
JOIN paper AS p USING (paper_id)
WHERE f.largest_size_mm IS NOT NULL
ORDER BY f.largest_size_mm DESC, reference
LIMIT 10;
