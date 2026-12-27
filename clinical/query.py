"""Step 4: the only way to ask questions. Returns counts, never records.

Two protections:
  1. A count under 10 is refused (zero included, and the reply does not say which).
  2. A Ledger remembers earlier answers. If a new group differs from an answered one
     by only 1-9 people, subtracting the two counts would expose them, so it is refused.
"""
import threading
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

MIN_COUNT = 10


class Question(BaseModel):
    """Which patients to count. All given filters must be true for the same patient."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    diagnosis: Optional[str] = Field(None, description="SNOMED code, any date")
    drug: Optional[str] = Field(None, description="Generic name or RxNorm code")
    lab: Optional[str] = Field(None, description="LOINC code")
    above: Optional[float] = Field(None, description="Lab value strictly above")
    below: Optional[float] = Field(None, description="Lab value strictly below")
    gender: Optional[Literal["F", "M"]] = None
    min_age: Optional[int] = Field(None, ge=0, le=90, description="Age when the drug was first started")
    lab_after_drug: bool = Field(False, description="Lab must be on a later day than the first drug date")

    @model_validator(mode="after")
    def check_combination(self):
        if not (self.diagnosis or self.drug or self.lab):
            raise ValueError("give at least one of: diagnosis, drug, lab")
        if (self.above is not None or self.below is not None) and not self.lab:
            raise ValueError("above/below need a lab")
        if self.min_age is not None and not self.drug:
            raise ValueError("min_age needs a drug, because it is the age at first use")
        if self.lab_after_drug and not (self.drug and self.lab):
            raise ValueError("lab_after_drug needs a drug and a lab")
        return self


RESEARCH_QUESTION = Question(diagnosis="44054006", drug="metformin", min_age=18,
                             lab="4548-4", above=5.7, lab_after_drug=True)


def matching_patients(con, q: Question):
    """Build the query one filter at a time. Values are always parameters, never SQL text."""
    joins, where, params = "", ["true"], {}
    if q.drug:
        joins = """JOIN (SELECT patient_id, min(start_date) AS first_day, arg_min(age, start_date) AS age
                         FROM medications
                         WHERE code = $drug OR list_contains(string_split(generic_name, ' / '), lower($drug))
                         GROUP BY patient_id) d USING (patient_id)"""
        params["drug"] = q.drug.strip()
    if q.min_age is not None:
        where.append("d.age >= $min_age")
        params["min_age"] = q.min_age
    if q.gender:
        where.append("p.gender = $gender")
        params["gender"] = q.gender
    if q.diagnosis:
        where.append("EXISTS (SELECT 1 FROM conditions c WHERE c.patient_id = p.patient_id AND c.code = $diagnosis)")
        params["diagnosis"] = q.diagnosis.strip()
    if q.lab:
        test = ["o.patient_id = p.patient_id", "o.code = $lab"]
        params["lab"] = q.lab.strip()
        if q.above is not None:
            test.append("o.value > $above")
            params["above"] = q.above
        if q.below is not None:
            test.append("o.value < $below")
            params["below"] = q.below
        if q.lab_after_drug:
            test.append("o.date > d.first_day")
        where.append(f"EXISTS (SELECT 1 FROM observations o WHERE {' AND '.join(test)})")
    sql = f"SELECT p.patient_id FROM patients p {joins} WHERE {' AND '.join(where)}"
    return frozenset(pid for (pid,) in con.execute(sql, params).fetchall())


class Ledger:
    """Remembers answered groups for as long as the server runs."""

    def __init__(self, everyone=frozenset()):
        self.answered = {everyone} if everyone else set()   # the total is public
        self.lock = threading.Lock()

    def allows(self, group):
        with self.lock:
            for old in self.answered:
                nested = group <= old or old <= group
                if nested and 0 < len(group ^ old) < MIN_COUNT:
                    return False
            self.answered.add(group)
            return True


def answer(con, q: Question, ledger=None):
    group = matching_patients(con, q)
    if len(group) < MIN_COUNT:
        return {"status": "refused", "reason": f"Fewer than {MIN_COUNT} patients match."}
    if ledger and not ledger.allows(group):
        return {"status": "refused",
                "reason": "Too close to an earlier answer: comparing the two could reveal a few patients."}
    return {"status": "ok", "count": len(group)}
