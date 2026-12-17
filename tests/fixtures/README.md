# Saved answers

These files are answers saved from the real services on 10 December 2026, so
that the tests run with no network.

| File | Request |
|---|---|
| `crossref_known.json` | Crossref `works` filtered to the three anchor DOIs. Author lists cut to three names |
| `arxiv_known.xml` | arXiv API, `id_list=2011.06745,2309.13514` |
| `arxiv_oai_2011.06745.xml` | arXiv OAI-PMH `GetRecord` for 2011.06745 |
| `semanticscholar_search.json` | Five records from a Semantic Scholar search for KV3Sb5 |
| `openalex_work.json` | OpenAlex `works/doi:` lookup of the 2019 paper that first reported the compounds, with only its identifier, citation count and title |
| `openalex_cites.json` | One page of three records from OpenAlex `works` filtered to papers that cite an anchor paper |

Abstracts have been removed or replaced by a placeholder sentence, because
the tests need the structure of an answer and not the text of a paper.
