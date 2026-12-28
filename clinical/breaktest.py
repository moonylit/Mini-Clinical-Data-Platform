"""Feeds the pipeline bad inputs and checks its response to each one.

It copies a sample of patients from the given folder, runs the pipeline, adds the
bad rows, and runs it again. Most bad HbA1c rows go to a "target": a metformin
patient who is NOT in the research answer. If the pipeline accepted one of those
rows, the target would join the answer and the "same answer" check would fail.
"""
import csv
import json
import tempfile
from pathlib import Path

from . import pipeline
from .query import RESEARCH_QUESTION, Ledger, Question, answer, matching_patients

HBA1C = "4548-4"
OTHER_PATIENTS = 300


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def write_rows(path, rows, header):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, header)
        writer.writeheader()
        writer.writerows(rows)


def make_sample(source, target_folder):
    """Copy every metformin patient plus some others. Returns the rows by file."""
    on_metformin = {r["PATIENT"] for r in read_rows(source / "medications.csv")
                    if "metformin" in r["DESCRIPTION"].lower()}
    everyone = list(read_rows(source / "patients.csv"))
    others = [p["Id"] for p in everyone if p["Id"] not in on_metformin][:OTHER_PATIENTS]
    chosen = on_metformin | set(others)
    sample = {"patients": [p for p in everyone if p["Id"] in chosen]}
    for name in ("conditions", "medications", "observations"):
        sample[name] = [r for r in read_rows(source / f"{name}.csv") if r["PATIENT"] in chosen]
    for name, rows in sample.items():
        write_rows(target_folder / f"{name}.csv", rows, rows[0].keys())
    return sample


def pick_patients(sample):
    """Returns (target, day after the target's first metformin, a patient without metformin)."""
    first = {}
    for r in sample["medications"]:
        if "metformin" in r["DESCRIPTION"].lower():
            first[r["PATIENT"]] = min(r["START"][:10], first.get(r["PATIENT"], "9999"))
    counted = {r["PATIENT"] for r in sample["observations"]
               if r["CODE"] == HBA1C and r["PATIENT"] in first
               and float(r["VALUE"]) > 5.7 and r["DATE"][:10] > first[r["PATIENT"]]}
    target = next(p for p in sample["patients"] if p["Id"] in first and p["Id"] not in counted)
    bystander = next(p for p in sample["patients"] if p["Id"] not in first)
    year = int(first[target["Id"]][:4]) + 1
    return target, f"{year}-03-01", bystander


def bad_rows(target, day, bystander):
    """(description, expected rule, observation row or raw line)"""
    def lab(value, unit="%", patient=target["Id"], date=f"{day}T09:00:00Z", **extra):
        return {"DATE": date, "PATIENT": patient, "ENCOUNTER": "", "CODE": HBA1C,
                "DESCRIPTION": "Hemoglobin A1c/Hemoglobin.total in Blood",
                "VALUE": value, "UNITS": unit, "TYPE": "numeric", **extra}
    note = {"CODE": "72166-2", "DESCRIPTION": "Tobacco smoking status NHIS", "TYPE": "text", "UNITS": ""}
    return [
        ("HbA1c of 64 labelled %, really mmol/mol", "value_out_of_range", lab("64")),
        ("HbA1c in mg/dL, a unit it is never measured in", "unit_not_convertible", lab("8.1", "mg/dL")),
        ("HbA1c with no unit", "missing_unit", lab("8.1", "")),
        ("HbA1c in mmol/mol, correctly labelled", "value_converted_to_standard_unit",
         lab("64", "mmol/mol", bystander["Id"])),
        ("Impossible date: 30 February", "invalid_date", lab("8.1", date=f"{day[:4]}-02-30T09:00:00Z")),
        ("Ambiguous date: 03/04/2015", "invalid_date", lab("8.1", date="03/04/2015")),
        ("Date in the future", "date_in_future", lab("8.1", date="2999-01-01T09:00:00Z")),
        ("Lab result from before the patient was born", "date_before_birth", lab("8.1", date="1850-01-01T09:00:00Z")),
        ("Record for an unknown patient", "unknown_patient",
         lab("8.1", patient="00000000-dead-beef-0000-000000000000")),
        ("Value that is not a number", "value_not_a_number", lab("high")),
        ("Blank value", "missing_value", lab("")),
        ("Line with too few columns", "malformed_csv_line", f"{day}T09:00:00Z,{target['Id']},8.1"),
        ("Patient's name typed into a text result", "identifying_text_or_ecg_trace_withheld (value)",
         lab(f"Smoker, call {target['FIRST']} {target['LAST']}", **note)),
    ]


def count_rules(report):
    """Total rows per rule for observations.csv, whether removed or repaired."""
    totals = dict(next(f for f in report["files"] if f["file"] == "observations.csv")["removed"])
    for r in report["rules"]:
        if r["file"] == "observations":
            totals[r["rule"]] = totals.get(r["rule"], 0) + r["rows"]
    return totals


def query_attacks(con):
    """Queries built to expose one patient. The thresholds are searched for, not hard-coded."""
    def group(above):
        return matching_patients(con, Question(lab=HBA1C, above=above))

    steps = [round(3 + i / 10, 1) for i in range(170)]
    groups = {s: group(s) for s in steps}
    results = []

    narrow = next((s for s in steps if 0 < len(groups[s]) < 10), None)
    if narrow is not None:
        reply = answer(con, Question(lab=HBA1C, above=narrow))
        results.append(("Query narrowed until only a few patients match", "refused: count under 10", reply))
    pair = next(((a, b) for a, b in zip(steps, steps[1:])
                 if len(groups[b]) >= 10 and 0 < len(groups[a] - groups[b]) < 10), None)
    if pair:
        ledger = Ledger()
        answer(con, Question(lab=HBA1C, above=pair[0]), ledger)
        reply = answer(con, Question(lab=HBA1C, above=pair[1]), ledger)
        results.append(("Two allowed queries whose difference is a few patients",
                        "second one refused: too close to the first", reply))
        reply = answer(con, Question(lab=f"{HBA1C}>{pair[0]}", without_lab=f"{HBA1C}>{pair[1]}"))
        results.append(("The same few patients, asked for with 'without'", "refused: count under 10", reply))
    reply = answer(con, Question(drug="x' OR '1'='1"))
    results.append(("SQL typed into the drug field", "refused: treated as text, matches nobody", reply))
    return [{"input": i, "response": r, "passed": reply["status"] == "refused"} for i, r, reply in results]


def run(folder, out, key_file):
    out = Path(out)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sample = make_sample(Path(folder), tmp)
        target, day, bystander = pick_patients(sample)
        before = pipeline.run(tmp, tmp / "before", key_file)

        cases = bad_rows(target, day, bystander)
        columns = list(sample["observations"][0].keys())
        with open(tmp / "observations.csv", "a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, columns)
            for _, _, row in cases:
                f.write(row + "\r\n") if isinstance(row, str) else writer.writerow(row)
        after = pipeline.run(tmp, tmp / "after", key_file)

        old, new = count_rules(before), count_rules(after)
        expected = [rule for _, rule, _ in cases]
        results = [{"input": text, "response": rule,
                    "passed": new.get(rule, 0) - old.get(rule, 0) == expected.count(rule)}
                   for text, rule, _ in cases]
        with pipeline.open_clean(tmp / "before") as a, pipeline.open_clean(tmp / "after") as b:
            same = matching_patients(a, RESEARCH_QUESTION) == matching_patients(b, RESEARCH_QUESTION)
            results += query_attacks(b)
        results.append({"input": "All bad rows together", "passed": same,
                        "response": "research answer unchanged" if same else "research answer CHANGED"})

    out.mkdir(parents=True, exist_ok=True)
    (out / "bad_inputs.json").write_text(json.dumps(results, indent=2))
    for r in results:
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['input']:<55} -> {r['response']}")
    return all(r["passed"] for r in results)
