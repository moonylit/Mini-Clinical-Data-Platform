# Mini Clinical Data Platform

Turns four raw patient files into one clean, private dataset that answers questions with counts, never records.

**How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date? 66**

## Run it

Needs Python 3.11 or newer. Download and unzip the hackathon data, then:

```bash
pip install -r requirements.txt
python run.py pipeline --data path/to/coherent-clinical-data-csv
```

That one command works on any folder with the same four files. It takes about 10 seconds and writes to `output/`:

| File | Contents |
|---|---|
| `clean.duckdb` | The private dataset |
| `rejections.csv` | Every removed row: file, position and reason. No patient details. |
| `report.json` | Rows read, kept and removed, rows affected by each rule, and the answer |

`position` counts data rows from 1. For `malformed_csv_line` it is the line number in the file.

## Try to break it

```bash
python run.py break --data path/to/coherent-clinical-data-csv   # 13 bad rows, 4 hostile queries
python -m pytest                                                # needs no download
```

## Ask questions

```bash
python run.py serve      # web page on http://localhost:8000, API docs on /docs
python run.py ask --diagnosis 44054006 --drug metformin --min-age 18 --lab 4548-4 --above 5.7 --lab-after-drug
```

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

```bash
# Women on simvastatin, never on metformin, with cholesterol above 200 within two years of starting
python run.py ask --drug simvastatin --without-drug metformin --gender F --lab "2093-3>200" --within-days 730
```

The server takes the same filters at `GET /count`, for example `/count?drug=simvastatin&drug=metformin`. `GET /steps` also shows how each filter narrows the count. The server refuses any number that is too close to an earlier answer. `ask` is for a trusted person at the keyboard and only applies the under-10 rule.

## Where things are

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

The secret key is created at `.secret/pseudonym.key` on the first run. Keep it to get the same made-up IDs next time. Never share it or commit it.

Data: Coherent Data Set, MITRE, CC BY 4.0. All patients are synthetic.
