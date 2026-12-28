<h1 align="center">Mini Clinical Data Platform</h1>

<p align="center"><b>1.9 million messy hospital rows in. One private dataset out. It answers with counts, never records.</b></p>

<p align="center">
  <a href="https://github.com/moonylit/clinical-data-platform/actions/workflows/tests.yml"><img src="https://github.com/moonylit/clinical-data-platform/actions/workflows/tests.yml/badge.svg?branch=main" alt="Test status"></a>
</p>

<p align="center"><img src="docs/answer.gif" width="100%" alt="3,539 dots, one for each patient. They gather into 382, then 215, then 66."></p>

> **How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?**
>
> # 66

Every dot above is one synthetic patient. A separate script in plain Python, sharing no code with this project, also counted 66.

## Run it in two commands

Needs Python 3.11 or newer, and the hackathon data unzipped.

```bash
pip install -r requirements.txt
python run.py pipeline --data path/to/coherent-clinical-data-csv
```

About 10 seconds later you have the answer. To see the page above, run `python run.py serve` and open http://localhost:8000.

## Now try to find one patient

A few metformin patients never had an HbA1c test. Press **Run the attack** and watch someone try to corner them.

<p align="center"><img src="docs/attack.png" width="100%" alt="Four attack questions on the page. Three are refused and one gets the count 215."></p>

The third question is the clever one. Its own count is large and looks harmless, but **subtracting it from 215 would expose the few patients left over**. The server remembers what it has already answered, so it refuses.

## What the data was hiding

| Trap | What we did | Rows |
|---|---|--:|
| Globulin and eGFR results had the wrong unit label | Fixed the label, not the number | 27,413 |
| Same drug and start date, different stop date | Kept and flagged: they may be separate prescriptions | 16,910 |
| Events dated after the patient died | Kept and flagged: death certificates are filed days later | 2,222 |
| Heart traces and text that could identify someone | Withheld the value | 2,144 |
| The same row twice | Removed, and logged with a reason | 1,358 |
| Drugs that stopped before they started | Blanked the stop date, kept the start | 70 |

Only the repeated rows were removed. **Every row that goes in is either kept or logged with a reason**, or nothing is published.

## How it works

```mermaid
flowchart LR
    A[4 raw files] --> C[Clean] --> D[Make private] --> E{Leak check}
    E -- fails --> X[Nothing is published]
    E -- passes --> F[(Private dataset)]
    F --> G{Safe to answer?}
    G -- yes --> H[A count]
    G -- no --> R[Refused]
```

- **Real identities are never written out.** They stay in memory while it runs, and every ID becomes a keyed hash.
- **Dates move, the answer does not.** Each patient's dates shift by one secret number of days, so the gaps between events stay true.
- **Small groups stay hidden.** Any count under 10 is refused, and so is one that sits too close to an earlier answer.

## Try to break it

```bash
python run.py break --data path/to/coherent-clinical-data-csv
```

This adds 13 bad rows to a sample of the data and sends 4 hostile queries. All 18 checks pass, including the last one: with every bad row added at once, the answer does not change.

| We tried | It answered |
|---|---|
| HbA1c of 64 labelled %, really mmol/mol | `value_out_of_range` |
| 30 February | `invalid_date` |
| A lab result from before the patient was born | `date_before_birth` |
| A patient's name typed into a result | withheld |
| SQL typed into the drug field | refused: treated as text, matches nobody |

`python -m pytest` runs 70 more tests on a tiny invented hospital, with no download. GitHub runs them on every push.

## Ask your own question

```bash
# Women on simvastatin, never on metformin, with cholesterol above 200 within two years of starting
python run.py ask --drug simvastatin --without-drug metformin --gender F --lab "2093-3>200" --within-days 730
```

<details>
<summary><b>All filters, and the web API</b></summary>
<br>

All filters in one question must be true for the same patient:

| Filter | Meaning |
|---|---|
| `diagnosis`, `drug`, `lab` | Has it. Repeat for several. |
| `without_diagnosis`, `without_drug`, `without_lab` | Never had it. Repeat for several. |
| `min_age`, `max_age` | Age at the first dose |
| `lab_after_drug` | Labs must be on a later day than the first dose |
| `within_days` | Labs must be 1 to N days after the first dose |
| `gender` | `F` or `M` |

Write lab limits after the code: `4548-4>5.7`, `4548-4>5.7<9`. With one lab, `above` and `below` also work. With several drugs, the first one listed sets the first dose.

The server takes the same filters at `GET /count`, for example `/count?drug=simvastatin&drug=metformin`. `GET /steps` also shows how each filter narrows the count. The server refuses any number that is too close to an earlier answer. `ask` is for a trusted person at the keyboard and only applies the under-10 rule. API docs are at `/docs`.

</details>

<details>
<summary><b>What the pipeline writes to <code>output/</code></b></summary>
<br>

| File | Contents |
|---|---|
| `clean.duckdb` | The private dataset. It still has one row per event, so share the counts, not this file. |
| `rejections.csv` | Every removed row: file, position and reason. No patient details. |
| `report.json` | Rows read, kept and removed, rows affected by each rule, and the answer |

`position` counts data rows from 1. For `malformed_csv_line` it is the line number in the file.

</details>

<details>
<summary><b>Where things are in the code</b></summary>
<br>

| File | Job |
|---|---|
| `clinical/ingest.py` | Load the CSV files as text, log broken lines |
| `clinical/rules.py` | Units, limits and drug names, as plain data |
| `clinical/normalize.py` | Cleaning rules, in order |
| `clinical/privacy.py` | Made-up IDs, date shifting, leak check |
| `clinical/query.py` | The question format, the SQL, the refusals |
| `clinical/pipeline.py` | Runs the steps, publishes only if all checks pass |
| `clinical/breaktest.py` | The bad inputs |
| `clinical/api.py` | Web API |
| `clinical/static/` | The page. `dots.js` draws one dot per patient, `page.js` asks the API |
| `.github/workflows/tests.yml` | Runs the tests on a clean machine on every push |

</details>

## What it does not do

There is no login, questions cannot use OR, and the memory of past answers resets when the server restarts. Three or more overlapping answers could still be combined. [The one-page write-up](ONE_PAGE.md) explains how we would fix that, along with every design decision and the AI log. [The demo script](DEMO.md) walks through it in a few minutes.

The secret key is created at `.secret/pseudonym.key` on the first run. Keep it to get the same made-up IDs next time. Never share it or commit it.

Data: Coherent Data Set, MITRE, CC BY 4.0. All patients are synthetic.
