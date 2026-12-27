# Demo script (about 3 minutes)

Before recording: run `pipeline`, then `break`, then `serve`.

1. **The answer (30s).** Run `python run.py pipeline --data FOLDER`. Say: "1.9 million rows, one command, and the answer is 66. Every removed row is logged with a reason."
2. **A trap in the data (30s).** Open the page, "What cleaning did". Say: "27,413 results had the wrong unit label. Globulin of 2.7 g/L is impossible, so we fixed the label and not the number."
3. **Bad inputs (45s).** Run `python run.py break --data FOLDER`. Say: "Most of these rows target one patient who should not be counted. If we accepted one, the answer would change. It doesn't."
4. **Attacks (45s).** On the page, ask for lab 4548-4 above 9.5: refused. Then show the "difference is a few patients" line in the break results and explain subtraction.
5. **Close (30s).** Say what you left out and why, and one thing the AI got wrong.

## Practise for the live call

- Why must age be calculated before dates are shifted?
- Why does a test on the same day as the first metformin not count?
- Where would you add a new unit? (`CONVERSIONS` in `rules.py`)
- Where would you add a new filter? (`Question` and `matching_patients` in `query.py`)
- Why a keyed hash and not plain SHA-256? (Anyone could hash every possible SSN and compare.)
