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
python run.py break --data path/to/coherent-clinical-data-csv   # 13 bad rows, 3 hostile queries
python -m pytest                                                # needs no download
```

## Ask questions

```bash
python run.py serve      # web page on http://localhost:8000, API docs on /docs
python run.py ask --diagnosis 44054006 --drug metformin --min-age 18 --lab 4548-4 --above 5.7 --lab-after-drug
```

`GET /count` takes the same filters. The server also refuses a count that is too close to an earlier answer. `ask` is for a trusted person at the keyboard and only applies the under-10 rule.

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
| `clinical/api.py` | Web API and page |

The secret key is created at `.secret/pseudonym.key` on the first run. Keep it to get the same made-up IDs next time. Never share it or commit it.

Data: Coherent Data Set, MITRE, CC BY 4.0. All patients are synthetic.
