import pytest

from clinical import pipeline
from clinical.ingest import InputError
from clinical.privacy import PrivacyError
from clinical.query import RESEARCH_QUESTION, matching_patients
from clinical.rules import generic_name


def count(hospital):
    hospital.run()
    with pipeline.open_clean(hospital.out) as con:
        return len(matching_patients(con, RESEARCH_QUESTION))


# --- the research question ---

def test_base(hospital):
    assert count(hospital) == 12


@pytest.mark.parametrize("value, date, expected", [
    ("7.0", "2010-01-02T00:00:00Z", 13),   # the next day counts
    ("7.0", "2010-01-01T23:59:00Z", 12),   # same day does not, even hours later
    ("5.7", "2011-01-01T00:00:00Z", 12),   # must be above 5.7
    ("5.8", "2011-01-01T00:00:00Z", 13),
])
def test_lab_edges(hospital, value, date, expected):
    hospital.patient("x"), hospital.diabetes("x"), hospital.drug("x")
    hospital.hba1c("x", value, date)
    assert count(hospital) == expected


@pytest.mark.parametrize("birth, expected", [("1992-01-01", 13), ("1992-01-02", 12)])
def test_eighteenth_birthday(hospital, birth, expected):
    hospital.counted("x", birth=birth)     # metformin starts 2010-01-01
    assert count(hospital) == expected


def test_age_uses_earliest_metformin(hospital):
    hospital.counted("x", birth="1992-01-01")
    hospital.drug("x", start="2009-12-31T08:00:00Z")
    assert count(hospital) == 12


def test_unknown_age_is_not_adult(hospital):
    hospital.counted("x", birth="1960-13-45")
    assert count(hospital) == 12
    assert hospital.rule("patients", "bad_birth_date_blanked") == 1


# --- cleaning ---

@pytest.mark.parametrize("row, reason", [
    (dict(value="64"), "value_out_of_range"),
    (dict(unit="mg/dL"), "unit_not_convertible"),
    (dict(unit=""), "missing_unit"),
    (dict(value="nan"), "value_not_a_number"),
    (dict(value=" "), "missing_value"),
    (dict(date="2011-02-30"), "invalid_date"),
    (dict(date="01/02/2011"), "invalid_date"),
    (dict(date="2999-01-01"), "date_in_future"),
    (dict(date="1900-01-01"), "date_before_birth"),
    (dict(pid="nobody"), "unknown_patient"),
    (dict(), "repeated_row"),
])
def test_bad_lab_rows_are_logged(hospital, row, reason):
    hospital.hba1c(**{"pid": "p00", **row})
    assert count(hospital) == 12
    assert hospital.removed("observations") == {reason: 1}


def test_hba1c_is_converted(hospital):
    hospital.hba1c("p00", "64", "2012-01-01", "mmol/mol")
    hospital.run()
    assert hospital.sql("SELECT count(*) FROM observations WHERE value = 8.0 AND unit = '%'") == [(1,)]


def test_globulin_label_is_fixed_but_real_g_per_l_is_converted(hospital):
    for value, date in [("2.7", "2011-01-01"), ("27", "2011-01-02")]:
        hospital.rows["observations"].append(
            [date, "p00", "e1", "10834-0", "Globulin", value, "g/L", "numeric"])
    hospital.run()
    assert hospital.sql("SELECT value, unit FROM observations WHERE code = '10834-0'") == [(2.7, "g/dL")] * 2


def test_stop_before_start_keeps_the_prescription(hospital):
    hospital.drug("p00", start="2012-01-05", stop="2012-01-01")
    hospital.run()
    assert hospital.rule("medications", "bad_stop_date_blanked") == 1
    assert hospital.removed("medications") == {}


def test_broken_line_and_missing_files(hospital):
    hospital.rows["observations"].append(["2011-01-01", "p00"])
    hospital.run()
    assert hospital.removed("observations") == {"malformed_csv_line": 1}
    (hospital.folder / "conditions.csv").unlink()
    with pytest.raises(InputError, match="conditions.csv"):
        pipeline.run(hospital.folder, hospital.out, hospital.folder / "key")


def test_mixed_line_endings_and_unclosed_quote(hospital):
    assert count(hospital) == 12          # the fixture itself mixes Unix and Windows endings
    path = hospital.folder / "observations.csv"
    good = '2011-05-01,p00,e1,4548-4,Hemoglobin A1c,7.0,%,numeric\r\n'
    with open(path, "a", newline="") as f:
        f.write('2011-06-01,p00,e1,4548-4,"Hemoglobin A1c,7.0,%,numeric\r\n' + good * 3)
    report = pipeline.run(hospital.folder, hospital.out, hospital.folder / "key")
    lost = [r["rows"] for r in report["rules"] if r["rule"] == "lines_joined_by_quotes" and r["rows"]]
    assert lost == [3]


@pytest.mark.parametrize("source, generic", [
    ("24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet", "metformin"),
    ("Metformin hydrochloride 500 MG / sitagliptin 50 MG Oral Tablet", "metformin / sitagliptin"),
    ("NDA020503 200 ACTUAT Albuterol 0.09 MG/ACTUAT Metered Dose Inhaler", "albuterol"),
    ("Acetaminophen/Hydrocodone", "acetaminophen / hydrocodone"),
    ("Yaz 28 Day Pack", "drospirenone / ethinyl estradiol"),
    ("Sodium Chloride 9 MG/ML Injectable Solution", "sodium chloride"),
])
def test_generic_names(source, generic):
    assert generic_name(source) == generic


# --- privacy ---

def test_no_original_identifier_in_any_output(hospital):
    hospital.rows["observations"].append(
        ["2011-01-01", "p03", "e1", "72166-2", "Smoking", "call Firstp03 now", "", "text"])
    hospital.run()
    hospital_text = ""
    for (table,) in hospital.sql("SELECT table_name FROM duckdb_tables()"):
        hospital_text += str(hospital.sql(f"SELECT * FROM {table}"))
    for file in ("report.json", "rejections.csv"):
        hospital_text += (hospital.out / file).read_text()
    for secret in ("p03", "Firstp", "Lastp", "SSN-", "DRV-", "PAS-", "Main Street", "1960-05-20"):
        assert secret not in hospital_text


def test_ids_are_stable_with_one_key_and_differ_with_another(hospital):
    query = "SELECT patient_id FROM patients ORDER BY 1"
    hospital.run("one")
    first = hospital.sql(query)
    hospital.run("two")
    assert hospital.sql(query) == first
    (hospital.folder / "key").unlink()
    hospital.run("three")
    assert hospital.sql(query) != first


def test_dates_move_together(hospital):
    hospital.run()
    gaps = hospital.sql("""SELECT DISTINCT o.date - m.start_date FROM observations o
                           JOIN medications m USING (patient_id)""")
    assert gaps == [(365,)]
    assert hospital.sql("SELECT count(*) FROM medications WHERE start_date = '2010-01-01'") == [(0,)]


def test_nothing_is_published_when_a_leak_is_found(hospital):
    # A description naming ANOTHER patient is not caught by the first filter.
    hospital.rows["conditions"].append(["2011-01-01", "", "p00", "e1", "999", "Sister of Firstp05 Lastp05"])
    with pytest.raises(PrivacyError):
        hospital.run()
    assert list(hospital.out.iterdir()) == []


def test_the_example_record_on_the_page(hospital):
    hospital.patient("asha", birth="1971-03-14")
    hospital.drug("asha", start="2020-03-02T09:14:00Z")
    for _ in range(2):
        hospital.hba1c("asha", value="57", unit="mmol/mol", date="2020-06-10T08:30:00Z")
    hospital.rows["observations"].append(["2020-06-10T08:30:00Z", "asha", "e1", "10834-0", "Globulin", "2.7", "g/L", "numeric"])
    hospital.run()
    assert hospital.removed("observations") == {"repeated_row": 1}
    asha = "patient_id = (SELECT patient_id FROM observations WHERE code = '10834-0')"
    assert hospital.sql(f"SELECT generic_name, age FROM medications WHERE {asha}") == [("metformin", 48)]
    assert hospital.sql(f"SELECT value, unit FROM observations WHERE {asha} ORDER BY code") == [(2.7, "g/dL"), (7.4, "%")]
    gap = f"SELECT DISTINCT o.date - m.start_date FROM observations o JOIN medications m USING (patient_id) WHERE {asha}"
    assert hospital.sql(gap) == [(100,)]
