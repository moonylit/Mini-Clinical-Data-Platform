# Demo script (about 3 minutes)

Before recording: run `pipeline`, then `break`, then `serve`.

1. **The answer (30s).** Run `python run.py pipeline --data FOLDER`. Say: "1.9 million rows, one command, and the answer is 66. Every removed row is logged with a reason."
2. **A trap in the data (30s).** Open the page, "What cleaning did". Say: "27,413 results had the wrong unit label. Globulin of 2.7 g/L is impossible, so we fixed the label and not the number."
3. **Bad inputs (45s).** Run `python run.py break --data FOLDER`. Say: "Most of these rows target one patient who should not be counted. If we accepted one, the answer would change. It doesn't."
4. **Attacks (45s).** On the page, 66 dots form the answer. Click the steps under it to show how the patients narrow down, follow one made-up record from raw to counted, then press **Run the attack**. Say: "215 took metformin. If it also told us how many of them had an HbA1c test, subtracting would expose the few who didn't. So it refuses, and it refuses the direct question too. Our own steps go through the same check, which is why two of them are joined."
5. **Close (30s).** Say what you left out and why, and one thing the AI got wrong.

## Practise for the live call

Turn a new question into filters. Try each one on the page, then with `python run.py ask`:

- Diabetes, but never on metformin: `diagnosis=44054006`, `without_drug=metformin`
- Started simvastatin at 40 to 59: `drug=simvastatin`, `min_age=40`, `max_age=59`
- On both drugs: `drug=metformin`, `drug=simvastatin`
- HbA1c above 5.7 within two years of metformin: `drug=metformin`, `lab=4548-4>5.7`, `within_days=730`

Be ready to answer:

- Do the dots show who the patients are? (No. The page only receives counts, and picks the dots at random.)
- Why must age be calculated before dates are shifted?
- Why does a test on the same day as the first metformin not count?
- Where would you add a new unit? (`CONVERSIONS` in `rules.py`)
- Where would you add a new filter? (One field in `Question` and one line in `build_filters`, both in `query.py`)
- Why a keyed hash and not plain SHA-256? (Anyone could hash every possible SSN and compare.)
