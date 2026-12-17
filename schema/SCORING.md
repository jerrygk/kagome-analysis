# How extraction accuracy is scored

The rules on this page were fixed on 10 December 2026, before any hand label or model output existed, so that they could not be chosen to suit a result. The numbers are in `scoring_rules.json`, the code is `src/kgr/score.py`, and unit conversion is `src/kgr/units.py`.

## What is compared

A person labels a sample of papers by hand, writing each value as the paper states it. An extractor (simple text patterns, or a language model) fills the same columns for the same papers. Both are converted by rule to fixed units, degrees Celsius, hours, degrees per hour and millimetres, and then compared field by field.

Keeping the reading apart from the conversion matters. If a label says "1273 K" and a model says "1000 °C", they agree, and no one is penalised for a unit. If a model says "1273 °C", it has misread the unit, and the comparison shows it.

## Six outcomes for every cell

| Outcome | Meaning |
|---|---|
| `both_empty` | Neither gives a value: the paper does not state it |
| `match` | Both give a value, and they agree within the tolerance |
| `mismatch` | Both give a value, and they differ |
| `missed` | The label has a value and the extractor has none |
| `spurious` | The extractor gives a value that the label does not have |
| `adjudicate` | A filled cell could not be read by the unit rules, so a person decides |

## The two measures

For one field, with the counts above:

$$
\text{precision} = \frac{\text{match}}{\text{match} + \text{mismatch} + \text{spurious}},
\qquad
\text{recall} = \frac{\text{match}}{\text{match} + \text{mismatch} + \text{missed}} .
$$

Precision asks: of the values the extractor gave, what share is right? Recall asks: of the values that are in the papers, what share did it find and get right? A mismatch lowers both. Cells that are empty on both sides enter neither, because most papers state no recipe at all, and counting every empty cell as a success would make any extractor look accurate.

Each measure is reported with a 95 % Wilson interval, the standard interval for a proportion from a small number of trials.

## Tolerances

| Quantity | Agreement means |
|---|---|
| Temperature | within 5 °C |
| Hold time | within 5 % |
| Cooling rate (the slowest stage with a number) | within 5 % |
| Crystal size (the largest dimension) | within 10 % |
| Loading ratio | each fraction within 0.01 after scaling the parts to sum to one |

A range ("850–900 °C") matches a range when both ends agree. A range does not match a single value. A rate given only as a word ("slowly") matches the same word and does not match a number.

## Two halves, reported separately

Half of the hand-labelled sample was drawn at random from all preprints. The other half was drawn from papers in which the text patterns had already seen a rate or a size. The second half exists to supply enough recipes to measure, and it is easier than the literature as a whole, because those recipes are worded in ways simple patterns can read. Accuracy is therefore reported for each half separately, and only the random half says how an extractor performs on the literature.

## What is not scored automatically

Free-text cells (the flux as written, the outer container, the references a recipe is cited from, the location in the paper) are listed for a person to compare. A paper with two recipes is scored on its first and marked for a person to check.

## Amendment, 11 December 2026

Made after the first model readings and before any gold label existed. `units.parse_cooling` now skips a stage that describes heating ("heated to 1150 °C over 12 h") unless it also mentions cooling, and never derives a rate from a stage of zero span. Before the change, a programme written from the start of the heating gave a first "cooling" stage with a rate of 0 °C/h, which the record schema rightly refused. The tolerances in `scoring_rules.json` are unchanged.

A second change of the same day, also before any gold label existed: a programme with a stage described as slow but given no rate ("to 1173 K at 50 K/h, then to 923 K slowly") no longer yields the rate of its numbered stage as the growth rate. The slow stage is where the crystals grow, so the growth rate of such a programme is recorded as unknown, and the record is flagged `growth_rate_not_given`. This affects the stage 3 table and the stage 4 analysis, not the comparison of a model's reading with a person's, which compares the text as written.

A third change, on the evening of 11 December after the stage 4 records were checked against their papers: `units.parse_size_mm` reads a range whose ends carry different units ("2 mm–1 cm") as that range, 2 to 10 mm. Before, it read only the first end. Still before any gold label existed.

A fourth change, the same evening, from the cells where two independent model readings disagreed: a tilde between two numbers ("1~2 °C/hr") is read as a range, and nanometres are read as a length unit. Both disagreements were the parser's, not the readers'. Still before any gold label existed.

## Post hoc rule, 13 December 2026

Added after the model's reading had been scored against the reference labels, and therefore reported beside the frozen result and never in its place. `schema/scoring_rules_posthoc.json` repeats version 1 and switches on one rule, `formula_series`, under which a compound is compared at the level of its series. Minus signs are unified, the list of compositions of a doped series ("(x = 0, 0.02, ...)", ", x = 0", "(Ln: Ce to Tm)") is dropped, and "A and B" equals "A, B" in any order. A family name still differs from one of its members, and a specific composition still differs from its general formula. The rule was prompted by six compound disagreements that were differences of writing, and it was not tested on any other sample, which is why the frozen figure remains the result.

The cells that no rule could compare (unreadable values and papers with more than one recipe) were also compared by a further model, shown both readings and the full text. Its verdicts are kept outside this repository and are called model adjudication, never hand adjudication.
