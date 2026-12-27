"""A tiny invented hospital, so the tests run without the real download."""
import csv

import pytest

from clinical import pipeline

HEADERS = {
    "patients": "Id,BIRTHDATE,DEATHDATE,SSN,DRIVERS,PASSPORT,FIRST,LAST,MAIDEN,ADDRESS,GENDER",
    "conditions": "START,STOP,PATIENT,ENCOUNTER,CODE,DESCRIPTION",
    "medications": "START,STOP,PATIENT,ENCOUNTER,CODE,DESCRIPTION,REASONCODE",
    "observations": "DATE,PATIENT,ENCOUNTER,CODE,DESCRIPTION,VALUE,UNITS,TYPE",
}
METFORMIN = "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet"


class Hospital:
    def __init__(self, folder):
        self.folder = folder
        self.rows = {name: [] for name in HEADERS}

    def patient(self, pid, birth="1960-05-20", **extra):
        row = dict(zip(HEADERS["patients"].split(","),
                       [pid, birth, "", f"SSN-{pid}", f"DRV-{pid}", f"PAS-{pid}",
                        f"First{pid}", f"Last{pid}", "", f"{pid} Main Street", "F"]))
        self.rows["patients"].append(list({**row, **extra}.values()))

    def diabetes(self, pid, start="2012-01-01"):
        self.rows["conditions"].append([start, "", pid, "e1", "44054006", "Diabetes"])

    def drug(self, pid, start="2010-01-01T08:00:00Z", name=METFORMIN, code="860975", stop=""):
        self.rows["medications"].append([start, stop, pid, "e1", code, name, ""])

    def hba1c(self, pid, value="7.0", date="2011-01-01T08:00:00Z", unit="%"):
        self.rows["observations"].append([date, pid, "e1", "4548-4", "Hemoglobin A1c", value, unit, "numeric"])

    def counted(self, pid, **patient):
        """A patient who belongs in the research answer."""
        self.patient(pid, **patient)
        self.diabetes(pid)
        self.drug(pid)
        self.hba1c(pid)

    def run(self, name="out"):
        for table, rows in self.rows.items():
            with open(self.folder / f"{table}.csv", "w", newline="", encoding="utf-8") as f:
                f.write(HEADERS[table] + "\n")
                csv.writer(f).writerows(rows)
        self.out = self.folder / name
        self.report = pipeline.run(self.folder, self.out, self.folder / "key")
        return self.report

    def removed(self, table):
        return next(f["removed"] for f in self.report["files"] if f["file"] == f"{table}.csv")

    def rule(self, table, name):
        return next(r["rows"] for r in self.report["rules"] if (r["file"], r["rule"]) == (table, name))

    def sql(self, query):
        with pipeline.open_clean(self.out) as con:
            return con.execute(query).fetchall()


@pytest.fixture
def hospital(tmp_path):
    h = Hospital(tmp_path)
    for i in range(12):          # 12 patients who count, so the answer is not refused
        h.counted(f"p{i:02}")
    return h
