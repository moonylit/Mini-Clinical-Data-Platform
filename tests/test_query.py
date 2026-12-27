import pytest
from fastapi.testclient import TestClient

from clinical.api import create_app
from clinical.query import Ledger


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
])
def test_unclear_questions_are_rejected(client, query):
    assert client.get("/count", params=query).status_code == 422


def test_sql_in_a_field_is_only_text(client):
    assert ask(client, drug="x' OR '1'='1")["status"] == "refused"
