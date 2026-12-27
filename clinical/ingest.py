"""Step 1: load the four CSV files into one in-memory DuckDB store.

Everything is loaded as text. Nothing is guessed or converted here, so a bad
value reaches the rules in normalize.py and gets a named reason.
"""
import csv
from pathlib import Path

import duckdb

# The columns we use. Any other column in the file is ignored.
COLUMNS = {
    "patients": ["Id", "BIRTHDATE", "DEATHDATE", "SSN", "DRIVERS", "PASSPORT",
                 "FIRST", "LAST", "MAIDEN", "ADDRESS", "GENDER"],
    "conditions": ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"],
    "medications": ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "REASONCODE"],
    "observations": ["DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "VALUE", "UNITS", "TYPE"],
}


class InputError(Exception):
    """The folder cannot be used at all (missing file or missing column)."""


def read_header(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [name.strip() for name in next(csv.reader(f), [])]


def count_lines(path):
    """Lines that are not blank, header included."""
    with open(path, "rb") as f:
        return sum(1 for line in f if line.strip())


def load_folder(con, folder):
    """Load every file, trim blanks to NULL, and log lines that are not valid CSV."""
    folder = Path(folder)
    con.execute("CREATE TABLE rejections (file VARCHAR, position BIGINT, reason VARCHAR)")
    con.execute("CREATE TABLE notes (file VARCHAR, action VARCHAR, rule VARCHAR, n BIGINT)")
    con.execute("CREATE TABLE rows_read (file VARCHAR, n BIGINT)")

    for table, wanted in COLUMNS.items():
        path = folder / f"{table}.csv"
        if not path.is_file():
            raise InputError(f"Missing file: {table}.csv")
        header = read_header(path)
        by_upper = {name.upper(): name for name in header}
        missing = [c for c in wanted if c.upper() not in by_upper]
        if missing:
            raise InputError(f"{table}.csv is missing columns: {', '.join(missing)}")

        select = ", ".join(
            f"""nullif(trim("{by_upper[c.upper()]}"), '') AS {c.lower()}""" for c in wanted)
        rejects = f"{table}_bad_lines"
        # position = the row's place in the file (1 = first data row that parsed).
        sql = f"""
            CREATE TABLE {table} AS
            SELECT row_number() OVER () AS position, {select}
            FROM read_csv($path, columns = $columns, header = true, auto_detect = false,
                          delim = ',', quote = '"', escape = '"', strict_mode = $strict,
                          store_rejects = true, rejects_table = '{rejects}',
                          rejects_scan = '{rejects}_scan')"""
        values = {"path": str(path), "columns": {name: "VARCHAR" for name in header}}
        try:
            con.execute(sql, {**values, "strict": True})
        except duckdb.InvalidInputException:
            # Strict mode stops on a file that mixes Windows and Unix line endings.
            con.execute(sql, {**values, "strict": False})
        # One line can raise several errors, so count distinct lines.
        con.execute(f"""
            INSERT INTO rejections
            SELECT DISTINCT '{table}', line, 'malformed_csv_line' FROM {rejects}""")
        con.execute(f"""
            INSERT INTO rows_read SELECT '{table}',
                (SELECT count(*) FROM {table}) + (SELECT count(DISTINCT line) FROM {rejects})""")
        # An unclosed quote makes the reader treat the lines after it as one value.
        # We cannot recover them, but we must not lose them silently.
        rows = con.execute("SELECT n FROM rows_read WHERE file = ?", [table]).fetchone()[0]
        con.execute("INSERT INTO notes VALUES (?, 'warning', 'lines_joined_by_quotes', ?)",
                    [table, max(0, count_lines(path) - 1 - rows)])
