"""Step 2: apply the cleaning rules.

Two kinds of outcome, both reported:
  reject()  removes a row and logs file, position and reason
  note()    keeps the row but counts a repair or a warning
Rules run in order, so each rejected row has exactly one reason: the first that applied.
"""
from pathlib import Path

from . import rules

LAB_TESTS = Path(__file__).parent / "reference" / "lab_tests.csv"
EVENT_DATE = {"conditions": "start", "medications": "start", "observations": "date"}


def reject(con, table, reason, where):
    con.execute(f"INSERT INTO rejections SELECT '{table}', position, '{reason}' FROM {table} WHERE {where}")
    con.execute(f"DELETE FROM {table} WHERE {where}")


def note(con, table, action, rule, where):
    n = con.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]
    con.execute("INSERT INTO notes VALUES (?, ?, ?, ?)", [table, action, rule, n])


def normalize(con):
    # One date format: the calendar date as written. The time of day is dropped.
    # Impossible dates (2019-02-30) and other formats (03/04/2020) become NULL.
    con.execute(r"""CREATE MACRO to_day(s) AS CASE WHEN regexp_full_match(s,
        '\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?')
        THEN try_cast(left(s, 10) AS DATE) END""")
    # Completed years: subtract one if the birthday has not come round yet.
    con.execute("""CREATE MACRO age_on(birth, day) AS year(day) - year(birth)
        - CASE WHEN (month(day), day(day)) < (month(birth), day(birth)) THEN 1 ELSE 0 END""")
    clean_patients(con)
    for table in EVENT_DATE:
        clean_events(con, table)
    clean_drug_names(con)
    clean_lab_values(con)
    remove_repeats(con)


def clean_patients(con):
    con.execute("UPDATE patients SET id = lower(id)")
    con.execute("ALTER TABLE patients ADD COLUMN birth_day DATE")
    con.execute("ALTER TABLE patients ADD COLUMN death_day DATE")
    con.execute("UPDATE patients SET birth_day = to_day(birthdate), death_day = to_day(deathdate)")

    reject(con, "patients", "missing_patient_id", "id IS NULL")
    # A bad birth date makes the age unknown, but the diagnoses are still useful.
    bad_birth = "birth_day IS NULL OR birth_day > current_date OR birth_day > death_day"
    note(con, "patients", "repaired", "bad_birth_date_blanked", bad_birth)
    con.execute(f"UPDATE patients SET birth_day = NULL WHERE {bad_birth}")
    # Same ID, different birth dates: we cannot know which is right, so age is unknown.
    conflict = """id IN (SELECT id FROM patients GROUP BY id
                         HAVING count(DISTINCT coalesce(birth_day, DATE '0001-01-01')) > 1)"""
    note(con, "patients", "repaired", "conflicting_birth_dates_blanked", conflict)
    con.execute(f"UPDATE patients SET birth_day = NULL WHERE {conflict}")
    reject(con, "patients", "repeated_patient_id",
           "position NOT IN (SELECT min(position) FROM patients GROUP BY id)")


def clean_events(con, table):
    """Rules shared by the three files that point at a patient."""
    date = EVENT_DATE[table]
    con.execute(f"UPDATE {table} SET patient = lower(patient)")
    con.execute(f"ALTER TABLE {table} ADD COLUMN day DATE")
    con.execute(f"UPDATE {table} SET day = to_day({date})")

    reject(con, table, "missing_patient_id", "patient IS NULL")
    reject(con, table, "unknown_patient", "patient NOT IN (SELECT id FROM patients)")
    reject(con, table, "missing_code", "code IS NULL")
    reject(con, table, "missing_date", f"{date} IS NULL")
    reject(con, table, "invalid_date", "day IS NULL")
    reject(con, table, "date_in_future", "day > current_date")
    reject(con, table, "date_before_birth",
           f"day < (SELECT birth_day FROM patients WHERE id = {table}.patient)")
    # Real in this data: death certificates are filed days after a death.
    note(con, table, "kept, flagged", "date_after_death",
         f"day > (SELECT death_day FROM patients WHERE id = {table}.patient)")
    note(con, table, "kept as unknown", "blank_encounter", "encounter IS NULL")

    # Age must be worked out now: birth dates never reach the clean dataset.
    con.execute(f"ALTER TABLE {table} ADD COLUMN age INTEGER")
    con.execute(f"""UPDATE {table} SET age = age_on(p.birth_day, {table}.day)
                    FROM patients p WHERE p.id = {table}.patient""")

    if table != "observations":
        con.execute(f"ALTER TABLE {table} ADD COLUMN stop_day DATE")
        con.execute(f"UPDATE {table} SET stop_day = to_day(stop)")
        note(con, table, "kept as unknown", "blank_stop_date (ongoing or not recorded)", "stop IS NULL")
        bad_stop = "(stop IS NOT NULL AND stop_day IS NULL) OR stop_day < day"
        note(con, table, "repaired", "bad_stop_date_blanked", bad_stop)
        con.execute(f"UPDATE {table} SET stop_day = NULL WHERE {bad_stop}")


def clean_drug_names(con):
    # A blank name is filled from another row with the same RxNorm code.
    note(con, "medications", "repaired", "blank_drug_name_filled_from_code", """description IS NULL AND code IN
        (SELECT code FROM medications WHERE description IS NOT NULL)""")
    con.execute("""UPDATE medications SET description = known.name
        FROM (SELECT code, mode(description) AS name FROM medications
              WHERE description IS NOT NULL GROUP BY code) known
        WHERE medications.description IS NULL AND known.code = medications.code""")
    reject(con, "medications", "missing_drug_name", "description IS NULL")

    con.execute("CREATE TABLE drug_names (description VARCHAR, generic VARCHAR)")
    names = [d for (d,) in con.execute("SELECT DISTINCT description FROM medications").fetchall()]
    if names:
        con.executemany("INSERT INTO drug_names VALUES (?, ?)",
                        [(d, rules.generic_name(d) or d.lower()) for d in names])
    con.execute("ALTER TABLE medications ADD COLUMN generic VARCHAR")
    con.execute("""UPDATE medications SET generic = n.generic
                   FROM drug_names n WHERE n.description = medications.description""")
    note(con, "medications", "standardized", "generic_drug_name", "generic <> description")


def clean_lab_values(con):
    """One unit per test. A number is never kept if we cannot be sure of its unit."""
    con.execute("CREATE TABLE lab_tests AS SELECT * FROM read_csv(?, header = true, all_varchar = true)",
                [str(LAB_TESTS)])
    con.execute("CREATE TABLE unit_alias (written VARCHAR, unit VARCHAR)")
    con.executemany("INSERT INTO unit_alias VALUES (?, ?)", list(rules.UNIT_ALIASES.items()))
    con.execute("CREATE TABLE conversion (code VARCHAR, written VARCHAR, factor DOUBLE, plus DOUBLE, digits INTEGER)")
    con.executemany("INSERT INTO conversion VALUES (?, ?, ?, ?, ?)", rules.CONVERSIONS)
    con.execute("CREATE TABLE relabel (code VARCHAR, written VARCHAR, unit VARCHAR, below DOUBLE)")
    con.executemany("INSERT INTO relabel VALUES (?, ?, ?, ?)", rules.RELABELS)
    con.execute("CREATE TABLE limits (code VARCHAR, low DOUBLE, high DOUBLE)")
    con.executemany("INSERT INTO limits VALUES (?, ?, ?)", [(c, *lh) for c, lh in rules.LIMITS.items()])

    reject(con, "observations", "missing_value", "value IS NULL")

    # Tests that are not in our reference file: take the most common type and unit.
    con.execute("""INSERT INTO lab_tests
        SELECT code, NULL, mode(units), coalesce(mode(lower(type)), 'text') FROM observations
        WHERE code NOT IN (SELECT code FROM lab_tests) GROUP BY code""")

    con.execute("""
        CREATE TABLE labs AS
        SELECT o.* EXCLUDE (units), t.kind = 'numeric' AS is_number, t.unit AS standard_unit,
               coalesce(t.name, o.description, o.code) AS name,
               CASE WHEN a.written IS NOT NULL THEN a.unit
                    WHEN lower(o.units) = lower(t.unit) THEN t.unit
                    ELSE o.units END AS unit,
               o.units AS unit_written,
               CASE WHEN t.kind = 'numeric' THEN try_cast(o.value AS DOUBLE) END AS number,
               'none' AS unit_change
        FROM observations o JOIN lab_tests t USING (code)
        LEFT JOIN unit_alias a ON a.written = lower(o.units)""")
    con.execute("DROP TABLE observations")
    con.execute("ALTER TABLE labs RENAME TO observations")

    reject(con, "observations", "value_not_a_number",
           "is_number AND (number IS NULL OR NOT isfinite(number))")
    reject(con, "observations", "missing_unit",
           "is_number AND unit IS NULL AND standard_unit IS NOT NULL")

    con.execute("""UPDATE observations SET unit = r.unit, unit_change = 'relabelled' FROM relabel r
        WHERE r.code = observations.code AND r.written = lower(observations.unit) AND number < r.below""")
    con.execute("""UPDATE observations SET number = round(number * c.factor + c.plus, c.digits),
        unit = standard_unit, unit_change = 'converted' FROM conversion c
        WHERE is_number AND c.code = observations.code AND c.written = lower(observations.unit)""")
    reject(con, "observations", "unit_not_convertible",
           "is_number AND unit IS DISTINCT FROM standard_unit")
    reject(con, "observations", "value_out_of_range", """EXISTS (SELECT 1 FROM limits l
        WHERE l.code = observations.code AND number NOT BETWEEN l.low AND l.high)""")

    note(con, "observations", "repaired", "value_converted_to_standard_unit", "unit_change = 'converted'")
    note(con, "observations", "repaired", "wrong_unit_label_corrected", "unit_change = 'relabelled'")
    note(con, "observations", "standardized", "unit_spelling",
         "unit_change = 'none' AND unit IS DISTINCT FROM unit_written")


def remove_repeats(con):
    """Keep the first copy. Compared after cleaning, so '7' and '7.0' are the same value."""
    keys = {
        "conditions": "patient, start, stop_day, code",
        "medications": "patient, start, stop_day, code",
        "observations": "patient, date, code, description, number, CASE WHEN is_number THEN NULL ELSE value END",
    }
    for table, key in keys.items():
        reject(con, table, "repeated_row", f"""position IN (SELECT position FROM
            (SELECT position, row_number() OVER (PARTITION BY {key} ORDER BY position) AS copy
             FROM {table}) WHERE copy > 1)""")
    note(con, "medications", "kept, flagged", "same_drug_and_start_but_different_stop",
         """(patient, start, code) IN (SELECT (patient, start, code) FROM medications
             GROUP BY patient, start, code HAVING count(*) > 1)""")
    note(con, "observations", "kept, flagged", "same_test_and_time_but_different_value",
         """(patient, date, code, description) IN (SELECT (patient, date, code, description)
             FROM observations GROUP BY patient, date, code, description HAVING count(*) > 1)""")
