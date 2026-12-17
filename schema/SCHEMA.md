# The growth record: draft 0.2

This is a draft for discussion, and the fields may still change once the 30 papers of the hand-labelling sample have been labelled. The machine-readable form is `growth_record.schema.json`, and `example_record.json` shows one filled record.

## What one record is

One record is one growth attempt. For a laboratory record that is one sealed tube. For a paper it is one recipe as the paper reports it, so a paper that gives two programmes yields two records, and a paper that only cites another paper's recipe yields one short record that points to it.

## The design choices, and why

**A failed growth is a first-class record.** `outcome.status` is one of `success`, `partial`, `failed` or `not_reported`, and a failed or partial record carries a `failure_mode` (no crystals, wrong phase, flux only, overflow or leak, ampoule failure, too small to use). A failed record has the same recipe fields as a successful one. The reason is statistical: a model that sees only successes cannot learn where the boundary of success lies, and a published recipe is a success by selection.

**Where a recipe came from is recorded.** `recipe_origin.kind` says whether the recipe is the paper's own, cited from another paper, or modified from a cited one, and `cites` lists the sources. Most papers on these compounds inherit their recipe, so counting every paper as an independent observation would count one recipe many times. This field is what allows the analysis to use each recipe once, and it also lets the lineage of recipes be drawn.

**What was weighed is kept apart from what grew.** `loading` holds the molar parts put into the crucible, flux included. `outcome.composition_at_percent` holds the measured composition of a crystal. The two answer different questions, and for a self-flux growth they are never equal.

**A crystal size says how it was obtained.** `size_basis` separates a measured size from one judged by eye, read from a photograph with a scale, or stated as "typical" or "up to". `size_refers_to` separates the as-grown crystal from the piece that was cut for a measurement, because many papers give only the latter. A regression on size is only as good as this distinction.

**A cooling rate is kept as written.** Papers give a rate ("2 °C/h"), a range ("2–4"), a span with a duration ("to 780 °C over 300 h") or a word ("slowly"). `rate_c_per_h` holds a single number when there is one, `rate_is_derived` marks a rate computed from a span and a duration, and `rate_stated_as` keeps a range or a word. Nothing is guessed.

**Evidence is a pointer, not a quotation.** `source.locator` says where the recipe is in the source ("Methods, first paragraph"). The text of papers is not copied into the data set beyond short phrases that state a value, which keeps the data set free of copyright questions and lets anyone check a record against its source.

**Every source carries its licence and the version that was read.** A preprint and its journal version can give different numbers, so `version_read` records which one the facts came from.

**Visibility is explicit.** `visibility` is `public` or `private_until_permission`. Records from a laboratory notebook stay private until the group leader agrees, and the build of the public table drops them by this field.

## Units and ranges checked by rule

Temperatures are in °C (kelvin is converted), times in hours, rates in °C per hour, sizes in millimetres. The schema rejects a maximum temperature outside 300 to 1400 °C, a hold longer than 2000 h (500 h in draft 0.1), a cooling rate above 400 °C/h and a crystal above 50 mm. These limits are wide on purpose: their job is to catch a unit mistake (kelvin read as °C, micrometres read as millimetres), not to judge the chemistry.

## Open points in this draft

- A field for how robust the crystals are (fragile, robust), which a grower notices first and papers rarely state.
- A status for a growth whose outcome is not known, such as a tube still in the furnace when the record ends. `not_reported` is meant for papers and does not fit.
- Whether doped crystals need their own fields for nominal and measured dopant level.
- Whether to record the furnace type and the position of the tube, which papers rarely give and laboratory records do.
- Whether thickness deserves its own field, since these crystals are thin plates and "size" usually means the lateral size.
- How to label laboratories (`lab_id`) in a way that is fair and reproducible, for example by the corresponding author's institution.

## Changes in draft 0.2 (11 December 2026)

Three changes were needed once model readings of the whole corpus were turned into records.

- `method` may be `null`. A paper that only cites its recipe often does not say whether it was a self-flux growth, and the earlier draft forced a choice the paper does not make.
- `recipe_origin.cites` may hold a shortened reference entry (first author, journal, volume, page, year) when no DOI or arXiv number is printed. Most preprints cite by number, and the reference list is the only place the cited paper is named.
- The upper bound on `programme.hold_time_h` is raised from 500 h to 2000 h. A paper in the corpus grows a related compound by vapour transport over three weeks (504 h), which is a real programme and not a misreading; the narrower range for flux growth is kept as a rule check in `kgr.records` instead, where a value outside it is flagged rather than refused.

Records written in stage 3 carry `schema_version` "0.2". Draft 0.1 records remain valid.
