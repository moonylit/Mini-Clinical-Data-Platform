import pytest
from fastapi.testclient import TestClient

from clinical import pipeline
from clinical.api import create_app
from clinical.query import Ledger, Question, answer_in_steps, matching_patients


@pytest.fixture
def client(hospital):
    for i in range(12):                       # 12 more people, on another drug
        hospital.patient(f"s{i:02}", GENDER="M")
        hospital.drug(f"s{i:02}", name="Simvastatin 10 MG Oral Tablet", code="314231")
    for i in range(3):                        # 3 of them also take metformin
        hospital.drug(f"s{i:02}")
    hospital.run()
    return TestClient(create_app(hospital.out))


def ask(client, **q):
    return client.get("/count", params=q).json()


def test_counts(client):
    assert ask(client, drug="simvastatin") == {"status": "ok", "count": 12}
    assert client.get("/research-question").json()["count"] == 12


def test_page_and_its_files_load(client):
    for path in ("/", "/static/style.css", "/static/dots.js", "/static/page.js"):
        assert client.get(path).status_code == 200


def test_menus_only_list_what_enough_patients_have(hospital):
    hospital.drug("p00", name="Raredrug 10 MG Oral Tablet", code="999")
    hospital.run()
    menus = TestClient(create_app(hospital.out)).get("/options").json()
    assert menus["diagnosis"] == [{"code": "44054006", "name": "Type 2 diabetes"}]
    assert [d["code"] for d in menus["drug"]] == ["metformin"]
    assert menus["lab"] == [{"code": "4548-4", "name": "HbA1c", "unit": "%"}]


def test_small_and_zero_counts_look_the_same(client):
    small = ask(client, drug="metformin", gender="M")
    assert small["status"] == "refused"
    assert small == ask(client, drug="no such drug")


def test_difference_attack_is_refused(client):
    # Everyone on metformin (15) minus the published research group (12) = 3 people.
    assert "comparing" in ask(client, drug="metformin")["reason"]


def test_ledger_repeats_and_unrelated_groups():
    ledger = Ledger()
    big = frozenset(range(100))
    assert ledger.allows(big) and ledger.allows(big)
    assert not ledger.allows(frozenset(range(95)))
    assert ledger.allows(frozenset(range(90)))


@pytest.mark.parametrize("query", [
    {}, {"gender": "F"}, {"drug": "metformin", "typo": "1"}, {"diagnosis": "1", "above": "5"},
    {"lab": "4548-4", "above": "nan"}, {"lab": "4548-4", "min_age": "18"},
    {"lab": ["4548-4", "2339-0"], "above": "5"}, {"lab": "4548-4>5", "above": "5"},
    {"lab": "4548-4>high"}, {"drug": "metformin", "within_days": "30"},
])
def test_unclear_questions_are_rejected(client, query):
    assert client.get("/count", params=query).status_code == 422


def test_sql_in_a_field_is_only_text(client):
    assert ask(client, drug="x' OR '1'='1")["status"] == "refused"


# --- wider questions ---
# Four invented patients, a to d, with metformin from 2010-01-01.

@pytest.fixture
def matches(hospital):
    hospital.rows = {name: [] for name in hospital.rows}
    for pid, birth in [("a", "1980-01-01"), ("b", "1970-01-01"), ("c", "1960-01-01"), ("d", "1950-01-01")]:
        hospital.patient(pid, birth=birth)
        hospital.drug(pid)
    hospital.diabetes("a"), hospital.diabetes("b")
    hospital.rows["conditions"].append(["2011-01-01", "", "b", "e1", "59621000", "Hypertension"])
    hospital.drug("a", name="Simvastatin 10 MG Oral Tablet", code="314231", start="2005-01-01")
    hospital.hba1c("a", "8.0", "2010-01-31")      # day 30
    hospital.hba1c("b", "8.0", "2010-02-01")      # day 31
    hospital.hba1c("c", "6.0", "2010-01-01")      # day 0
    hospital.hba1c("c", "9.0", "2009-01-01")      # before the first dose
    hospital.run()
    names = {}
    with pipeline.open_clean(hospital.out) as con:
        for pid, birth_age in [("a", 30), ("b", 40), ("c", 50), ("d", 60)]:
            q = Question(drug="metformin", min_age=birth_age, max_age=birth_age)
            (made_up,) = matching_patients(con, q)
            names[made_up] = pid
        yield lambda **q: "".join(sorted(names[p] for p in matching_patients(con, Question(**q))))


@pytest.mark.parametrize("question, expected", [
    (dict(diagnosis=["44054006", "59621000"]), "b"),
    (dict(drug=["metformin", "simvastatin"]), "a"),
    (dict(drug="metformin", without_drug="simvastatin"), "bcd"),
    (dict(drug="metformin", without_diagnosis="44054006"), "cd"),
    (dict(without_lab="4548-4"), "d"),
    (dict(without_lab="4548-4>8.5"), "abd"),
    (dict(drug="metformin", min_age=40, max_age=50), "bc"),
    (dict(drug="metformin", lab="4548-4", within_days=30), "a"),
    (dict(drug="metformin", lab="4548-4", within_days=31), "ab"),
    (dict(drug="metformin", lab="4548-4", lab_after_drug=True), "ab"),
    (dict(lab="4548-4>5.7<8"), "c"),
    (dict(lab=["4548-4>8.5", "4548-4<7"]), "c"),        # two different tests may match
    (dict(lab="4548-4>6<8"), ""),                       # one test must pass both limits
    (dict(drug=["simvastatin", "metformin"], max_age=25), "a"),   # the first drug sets the age
])
def test_wider_questions(matches, question, expected):
    assert matches(**question) == expected


def test_new_and_old_ways_to_write_a_limit_agree(client):
    old = ask(client, drug="metformin", lab="4548-4", above=5.7)
    assert old == ask(client, drug="metformin", lab="4548-4>5.7") == {"status": "ok", "count": 12}


def test_repeated_filters_in_the_address(client):
    reply = client.get("/count?drug=simvastatin&drug=metformin").json()
    assert reply["status"] == "refused"       # only 3 people take both


# --- steps ---

def test_steps_hide_a_small_drop(client):
    # 15 take metformin, 12 of them have diabetes: the drop of 3 must not show.
    steps = client.get("/steps", params={"drug": "metformin", "diagnosis": "44054006"}).json()["steps"]
    assert [s["count"] for s in steps] == [12, 12]
    with_drug_first = client.get("/steps", params={"drug": "metformin", "lab": "4548-4"}).json()["steps"]
    assert with_drug_first == [{"filter": "took metformin, and had HbA1c", "count": 12}]


def test_steps_are_remembered_by_the_ledger(hospital):
    for i in range(30):
        hospital.patient(f"x{i}")
        hospital.drug(f"x{i}")
    hospital.run()
    with pipeline.open_clean(hospital.out) as con:
        ledger = Ledger()
        steps = answer_in_steps(con, Question(drug="metformin", lab="4548-4"), ledger)["steps"]
        assert [s["count"] for s in steps] == [42, 12]
        assert matching_patients(con, Question(drug="metformin")) in ledger.answered


def test_a_refused_question_has_no_steps(client):
    reply = client.get("/steps", params={"drug": "metformin", "gender": "M"}).json()
    assert reply == {"status": "refused", "reason": "Fewer than 10 patients match."}
