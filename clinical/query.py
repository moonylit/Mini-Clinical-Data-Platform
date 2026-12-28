"""Step 4: the only way to ask questions. Returns counts, never records.

Two protections:
  1. A count under 10 is refused (zero included, and the reply does not say which).
  2. A Ledger remembers earlier answers. If a new group differs from an answered one
     by only 1-9 people, subtracting the two counts would expose them, so it is refused.
"""
import re
import threading
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from .rules import COMMON_NAMES

MIN_COUNT = 10
LAB = re.compile(r"([\w-]+)\s*(?:>\s*(-?\d+(?:\.\d+)?))?\s*(?:<\s*(-?\d+(?:\.\d+)?))?")


def as_list(value):
    """One value or several: 'metformin' and ['metformin', 'insulin'] both work."""
    values = value if isinstance(value, (list, tuple)) else [value]
    return [v.strip() for v in values if v and v.strip()]


Several = Annotated[list[str], BeforeValidator(as_list), Field(max_length=10)]


class Question(BaseModel):
    """Which patients to count. Every filter must be true for the same patient."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    diagnosis: Several = Field([], description="SNOMED code, any date. Repeat for several.")
    drug: Several = Field([], description="Generic name or RxNorm code. The first one sets the start day.")
    lab: Several = Field([], description="LOINC code, with limits if needed: 4548-4 or 4548-4>5.7<9")
    without_diagnosis: Several = Field([], description="Never had this diagnosis")
    without_drug: Several = Field([], description="Never took this drug")
    without_lab: Several = Field([], description="Never had this lab result")
    above: Optional[float] = Field(None, description="Lab value strictly above (one lab only)")
    below: Optional[float] = Field(None, description="Lab value strictly below (one lab only)")
    gender: Optional[Literal["F", "M"]] = None
    min_age: Optional[int] = Field(None, ge=0, le=90, description="Youngest age on the start day")
    max_age: Optional[int] = Field(None, ge=0, le=89, description="Oldest age on the start day")
    lab_after_drug: bool = Field(False, description="Labs must be on a later day than the start day")
    within_days: Optional[int] = Field(None, ge=1, le=36500, description="Labs must be 1 to N days after the start day")

    @model_validator(mode="after")
    def check_combination(self):
        if not (self.diagnosis or self.drug or self.lab
                or self.without_diagnosis or self.without_drug or self.without_lab):
            raise ValueError("give at least one diagnosis, drug or lab")
        for text in self.lab + self.without_lab:
            if not LAB.fullmatch(text):
                raise ValueError("write a lab as CODE, CODE>5.7, CODE<9 or CODE>5.7<9")
        if self.above is not None or self.below is not None:
            if len(self.lab) != 1 or re.search("[<>]", self.lab[0]):
                raise ValueError("above/below need exactly one lab; for several, write CODE>5.7")
        if (self.min_age is not None or self.max_age is not None) and not self.drug:
            raise ValueError("an age needs a drug, because it is the age at first use")
        if (self.lab_after_drug or self.within_days) and not (self.drug and self.lab):
            raise ValueError("lab_after_drug and within_days need a drug and a lab")
        return self


RESEARCH_QUESTION = Question(diagnosis="44054006", drug="metformin", min_age=18,
                             lab="4548-4", above=5.7, lab_after_drug=True)

HAS_DIAGNOSIS = "EXISTS (SELECT 1 FROM conditions c WHERE c.patient_id = p.patient_id AND c.code = {})"
TAKES_DRUG = """EXISTS (SELECT 1 FROM medications m WHERE m.patient_id = p.patient_id
    AND (m.code = {0} OR list_contains(string_split(m.generic_name, ' / '), lower({0}))))"""
HAS_LAB = "EXISTS (SELECT 1 FROM observations o WHERE o.patient_id = p.patient_id AND {})"


def build_filters(q: Question):
    """Turn a question into [(words, SQL)] plus the values.
    Values are always parameters, never SQL text. To add a filter, add one line here."""
    filters, params = [], {}

    def param(value):
        params[f"v{len(params)}"] = value
        return f"$v{len(params) - 1}"

    def name(code):
        return COMMON_NAMES.get(code, code)

    def lab_tests(text, above=None, below=None):
        code, low, high = LAB.fullmatch(text).groups()
        low, high = low or above, high or below
        yield name(code), f"o.code = {param(code)}"
        if low is not None:
            yield f"above {low}", f"o.value > {param(float(low))}"
        if high is not None:
            yield f"below {high}", f"o.value < {param(float(high))}"

    for code in q.diagnosis:
        filters.append((f"have {name(code)}", HAS_DIAGNOSIS.format(param(code))))
    for drug in q.drug:
        filters.append((f"took {drug}", TAKES_DRUG.format(param(drug))))
    if q.min_age is not None:
        filters.append((f"were {q.min_age} or older when they started {q.drug[0]}", f"d.age >= {param(q.min_age)}"))
    if q.max_age is not None:
        filters.append((f"were {q.max_age} or younger when they started {q.drug[0]}", f"d.age <= {param(q.max_age)}"))
    if q.gender:
        filters.append((f"are recorded as {q.gender}", f"p.gender = {param(q.gender)}"))

    when, when_words = "true", ""
    if q.within_days:
        when = f"o.date - d.first_day BETWEEN 1 AND {param(q.within_days)}"
        when_words = f" within {q.within_days} days of starting {q.drug[0]}"
    elif q.lab_after_drug:
        when, when_words = "o.date > d.first_day", " on a later day"
    for text in q.lab:
        # Each part narrows the same single test: had it, then above, then below.
        words, tests = [], [when]
        for part, sql in lab_tests(text, q.above, q.below):
            words.append(part)
            tests.append(sql)
            filters.append((f"had {' '.join(words)}{when_words}", HAS_LAB.format(" AND ".join(tests))))

    for code in q.without_diagnosis:
        filters.append((f"never had {name(code)}", "NOT " + HAS_DIAGNOSIS.format(param(code))))
    for drug in q.without_drug:
        filters.append((f"never took {drug}", "NOT " + TAKES_DRUG.format(param(drug))))
    for text in q.without_lab:
        words, tests = zip(*lab_tests(text))
        filters.append((f"never had {' '.join(words)}", "NOT " + HAS_LAB.format(" AND ".join(tests))))
    return filters, params


def matching_patients(con, q: Question, steps=None):
    """The patients who pass every filter, or only the first `steps` filters."""
    filters, params = build_filters(q)
    where = " AND ".join(f"({sql})" for _, sql in filters[:steps]) or "true"
    # d = the first day on the first drug listed, and the age on that day.
    first_drug = q.drug[0] if q.drug else None
    sql = f"""
        WITH d AS (SELECT patient_id, min(start_date) AS first_day, arg_min(age, start_date) AS age
                   FROM medications WHERE code = $first_drug
                   OR list_contains(string_split(generic_name, ' / '), lower($first_drug))
                   GROUP BY patient_id)
        SELECT p.patient_id FROM patients p LEFT JOIN d USING (patient_id) WHERE {where}"""
    used = {k: v for k, v in params.items() if re.search(rf"\${k}\b", where)}
    return frozenset(pid for (pid,) in con.execute(sql, {**used, "first_drug": first_drug}).fetchall())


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
    return check(matching_patients(con, q), ledger)


def check(group, ledger):
    """The only place where a group of patients becomes a number."""
    if len(group) < MIN_COUNT:
        return {"status": "refused", "reason": f"Fewer than {MIN_COUNT} patients match."}
    if ledger and not ledger.allows(group):
        return {"status": "refused",
                "reason": "Too close to an earlier answer: comparing the two could reveal a few patients."}
    return {"status": "ok", "count": len(group)}


def answer_in_steps(con, q: Question, ledger: Ledger):
    """The answer, plus how the patients narrow down to it.

    Each step is checked like any other question. A step that is refused gets no
    number: its words are joined to the next step that is allowed.
    """
    final = answer(con, q, ledger)      # first, so that the steps give way to the answer
    if final["status"] != "ok":
        return final
    steps, words = [], []
    for i, (text, _) in enumerate(build_filters(q)[0], start=1):
        words.append(text)
        reply = check(matching_patients(con, q, steps=i), ledger)
        if reply["status"] == "ok":
            steps.append({"filter": ", and ".join(words), "count": reply["count"]})
            words = []
    return {**final, "steps": steps}


def options(con):
    """The diagnoses, drugs and lab tests a person can pick by name.
    One that fewer than 10 patients have is left out: being on the list would be a hint."""
    def rows(sql):
        return con.execute(sql.replace("ENOUGH", f"count(DISTINCT patient_id) >= {MIN_COUNT}")).fetchall()

    def name(code, text):
        text = re.sub(r"\s*(\[[^]]*\]|\((disorder|finding|situation)\))", "", text)
        text = COMMON_NAMES.get(code, text)
        return text[0].upper() + text[1:]

    diagnoses = rows("SELECT code, min(name) FROM conditions GROUP BY code HAVING ENOUGH")
    drugs = rows("""SELECT drug FROM (SELECT patient_id, unnest(string_split(generic_name, ' / ')) AS drug
                    FROM medications) GROUP BY drug HAVING ENOUGH""")
    labs = rows("""SELECT code, min(name), min(unit) FROM observations WHERE value IS NOT NULL
                   GROUP BY code HAVING ENOUGH""")
    by_name = lambda o: o["name"].lower()
    return {
        "diagnosis": sorted(({"code": c, "name": name(c, n)} for c, n in diagnoses), key=by_name),
        "drug": sorted(({"code": d, "name": d} for (d,) in drugs), key=by_name),
        "lab": sorted(({"code": c, "name": name(c, n), "unit": u} for c, n, u in labs), key=by_name),
    }
