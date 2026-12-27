"""Step 3: write the private dataset, then prove that nothing identifying is in it.

- Every ID, name and address becomes a keyed hash (HMAC-SHA256). The same input
  and key always give the same made-up ID; without the key it cannot be recomputed.
- Every date of one patient moves back by the same secret number of days.
- Birth dates are not kept. Ages are, with 90 and over grouped as 90.
- Fields that no query needs (city, zip, race, costs, ...) are never loaded at all.
"""
import hashlib
import hmac
import os
import secrets
from pathlib import Path

MAX_SHIFT_DAYS = 730
LONG_TEXT = 200      # ECG waveforms are stored as text and are biometric data
WITHHELD = "[withheld]"


class PrivacyError(Exception):
    """Identifying data was found in the output, so the output was not published."""


def load_key(path):
    """Read the secret key, or make one on the first run. Keep it to keep IDs stable."""
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    key = path.read_text().strip()
    if len(key) < 32:
        raise PrivacyError("The key file is too short; delete it to create a new one")
    return key.encode()


def add_functions(con, key):
    def digest(kind, value):
        return hmac.new(key, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()

    # kind is part of the hash, so an SSN and a passport with equal text get different IDs.
    con.create_function("made_up_id", lambda kind, value: f"{kind}-{digest(kind, value)[:20]}",
                        ["VARCHAR", "VARCHAR"], "VARCHAR")
    con.create_function("shift_days", lambda value: 1 + int(digest("shift", value)[:12], 16) % MAX_SHIFT_DAYS,
                        ["VARCHAR"], "INTEGER")


def withhold_identifying_text(con):
    """Free text may contain the patient's own details, or a raw ECG trace."""
    for table, column in [("conditions", "description"), ("medications", "generic"),
                          ("observations", "name"), ("observations", "value")]:
        # Join on distinct pairs first: 1.4 million rows hold few distinct texts.
        con.execute(f"""CREATE OR REPLACE TEMP TABLE unsafe AS
            SELECT t.patient, t.text FROM
                (SELECT DISTINCT patient, {column} AS text FROM {table}
                 WHERE try_cast({column} AS DOUBLE) IS NULL AND length({column}) <= {LONG_TEXT}) t
            JOIN patients p ON p.id = t.patient,
            LATERAL (SELECT unnest([p.first, p.last, p.maiden, p.ssn, p.drivers, p.passport,
                                    p.address, p.id]) AS secret) s
            WHERE length(s.secret) >= 3 AND contains(
                ' ' || regexp_replace(lower(t.text), '[^[:alnum:]]+', ' ', 'g') || ' ',
                ' ' || regexp_replace(lower(s.secret), '[^[:alnum:]]+', ' ', 'g') || ' ')""")
        where = f"""length({column}) > {LONG_TEXT}
            OR (patient, {column}) IN (SELECT (patient, text) FROM unsafe)"""
        n = con.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]
        con.execute("INSERT INTO notes VALUES (?, 'repaired', ?, ?)",
                    [table, f"identifying_text_or_ecg_trace_withheld ({column})", n])
        con.execute(f"UPDATE {table} SET {column} = '{WITHHELD}' WHERE {where}")


def write_private_dataset(con, path, key):
    """Write to `path`. The caller publishes it only after check_for_leaks() passes."""
    add_functions(con, key)
    # Not least(age, 90): that skips NULL and would turn an unknown age into 90.
    con.execute("CREATE MACRO top_age(a) AS CASE WHEN a > 90 THEN 90 ELSE a END")
    withhold_identifying_text(con)
    con.execute("""CREATE TABLE person AS SELECT id, made_up_id('PT', id) AS patient_id,
                   shift_days(id) AS shift FROM patients""")
    con.execute("""CREATE TABLE visit AS SELECT encounter, made_up_id('EN', encounter) AS encounter_id FROM
        (SELECT encounter FROM conditions UNION SELECT encounter FROM medications
         UNION SELECT encounter FROM observations) WHERE encounter IS NOT NULL""")

    con.execute(f"ATTACH '{str(path).replace(chr(39), chr(39) * 2)}' AS clean")
    con.execute("""CREATE TABLE clean.patients AS
        SELECT person.patient_id, CASE WHEN upper(gender) IN ('F', 'M') THEN upper(gender) END AS gender,
               deathdate IS NOT NULL AS deceased
        FROM patients JOIN person USING (id) ORDER BY 1""")
    # Kept apart from the research tables and never used by the query API.
    con.execute("""CREATE TABLE clean.made_up_identifiers AS
        SELECT person.patient_id,
               made_up_id('NM', concat_ws(' ', first, last, maiden)) AS name_id,
               made_up_id('AD', address) AS address_id, made_up_id('SS', ssn) AS ssn_id,
               made_up_id('DL', drivers) AS drivers_id, made_up_id('PP', passport) AS passport_id
        FROM patients JOIN person USING (id) ORDER BY 1""")

    shared = "person.patient_id, visit.encounter_id"
    joins = "JOIN person ON person.id = t.patient LEFT JOIN visit USING (encounter)"
    con.execute(f"""CREATE TABLE clean.conditions AS
        SELECT {shared}, day - shift AS start_date, stop_day - shift AS stop_date, code,
               (SELECT mode(c.description) FROM conditions c
                WHERE c.code = t.code AND c.description <> '{WITHHELD}') AS name,
               top_age(age) AS age
        FROM conditions t {joins} ORDER BY 1, 3""")
    con.execute(f"""CREATE TABLE clean.medications AS
        SELECT {shared}, day - shift AS start_date, stop_day - shift AS stop_date, code,
               generic AS generic_name, reasoncode AS reason_code, top_age(age) AS age
        FROM medications t {joins} ORDER BY 1, 3""")
    con.execute(f"""CREATE TABLE clean.observations AS
        SELECT {shared}, day - shift AS date, code, name, number AS value,
               CASE WHEN NOT is_number THEN value END AS text_value,
               CASE WHEN is_number THEN unit END AS unit, top_age(age) AS age
        FROM observations t {joins} ORDER BY 1, 3""")


def check_for_leaks(con):
    """Search every text column of the finished dataset for original identifiers."""
    con.execute("""CREATE TABLE secret_ids AS SELECT DISTINCT lower(v) AS v FROM
        (SELECT unnest([id, ssn, drivers, passport, address]) AS v FROM patients
         UNION ALL SELECT encounter FROM visit) WHERE v IS NOT NULL""")
    columns = con.execute("""SELECT table_name, column_name FROM duckdb_columns()
        WHERE database_name = 'clean' AND data_type = 'VARCHAR'""").fetchall()
    for table, column in columns:
        found = con.execute(rf"""
            WITH texts AS (SELECT DISTINCT {column} AS t FROM clean.{table} WHERE {column} IS NOT NULL)
            SELECT (SELECT count(*) FROM texts WHERE lower(t) IN (SELECT v FROM secret_ids))
                 + (SELECT count(*) FROM texts WHERE regexp_matches(lower(t),
                    '[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-|\b\d{{3}}-\d{{2}}-\d{{4}}\b'))
        """).fetchone()[0]
        if not column.endswith("_id"):   # full names, in the few columns that hold words
            found += con.execute(f"""
                WITH texts AS (SELECT DISTINCT lower({column}) AS t FROM clean.{table})
                SELECT count(*) FROM texts, patients
                WHERE contains(t, lower(first)) AND contains(t, lower(last))""").fetchone()[0]
        if found:
            raise PrivacyError(f"Identifying data found in {table}.{column}; nothing was published")
    return len(columns)
