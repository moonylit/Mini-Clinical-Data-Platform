"""Runs the steps in order and publishes the result only if every check passes."""
import csv
import json
import os
import time
from pathlib import Path

import duckdb

from .ingest import COLUMNS, load_folder
from .normalize import normalize
from .privacy import check_for_leaks, load_key, write_private_dataset
from .query import RESEARCH_QUESTION, answer

DATASET = "clean.duckdb"


def run(folder, out, key_file):
    started = time.time()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    # Raw identities live only in memory, so they are never written to disk.
    con = duckdb.connect(config={"temp_directory": ""})
    draft = out / "draft.duckdb"
    draft.unlink(missing_ok=True)
    try:
        load_folder(con, folder)
        normalize(con)
        write_private_dataset(con, draft, load_key(key_file))
        columns_checked = check_for_leaks(con)
        report = build_report(con, columns_checked)
        rejections = con.execute("SELECT * FROM rejections ORDER BY file, position").fetchall()
        con.execute("DETACH clean")
    except BaseException:
        con.close()
        draft.unlink(missing_ok=True)
        raise
    con.close()

    os.replace(draft, out / DATASET)
    with open(out / "rejections.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["file", "position", "reason"])
        writer.writerows(rejections)
    with open_clean(out) as clean:
        report["research_answer"] = answer(clean, RESEARCH_QUESTION)
    report["seconds"] = round(time.time() - started, 1)
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return report


def open_clean(out):
    return duckdb.connect(str(Path(out) / DATASET), read_only=True)


def build_report(con, columns_checked):
    files = []
    for table in COLUMNS:
        read = con.execute("SELECT n FROM rows_read WHERE file = ?", [table]).fetchone()[0]
        kept = con.execute(f"SELECT count(*) FROM clean.{table}").fetchone()[0]
        reasons = dict(con.execute("""SELECT reason, count(*) FROM rejections WHERE file = ?
                                      GROUP BY reason ORDER BY 2 DESC, 1""", [table]).fetchall())
        # Every input row must be either kept or logged. If not, the pipeline has a bug.
        if read != kept + sum(reasons.values()):
            raise RuntimeError(f"{table}: {read} rows read, but {kept} kept and {sum(reasons.values())} logged")
        files.append({"file": f"{table}.csv", "read": read, "kept": kept, "removed": reasons})
    notes = con.execute("SELECT file, action, rule, n FROM notes ORDER BY file, action, rule").fetchall()
    return {"files": files,
            "rules": [dict(zip(["file", "action", "rule", "rows"], n)) for n in notes],
            "leak_check": f"passed: {columns_checked} text columns searched"}
