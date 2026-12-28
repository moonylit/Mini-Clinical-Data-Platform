"""Query API. It opens only the private dataset, read-only, and returns only counts."""
import json
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .pipeline import DATASET, open_clean
from .query import RESEARCH_QUESTION, Ledger, Question, answer, answer_in_steps, options

STATIC = Path(__file__).parent / "static"


def create_app(out):
    out = Path(out)
    if not (out / DATASET).exists():
        raise SystemExit("No dataset yet. Run first: python run.py pipeline --data FOLDER")
    con = open_clean(out)
    everyone = frozenset(p for (p,) in con.execute("SELECT patient_id FROM patients").fetchall())
    ledger = Ledger(everyone)
    research = answer_in_steps(con, RESEARCH_QUESTION, ledger)   # published, so the ledger must know it
    choices = options(con)

    app = FastAPI(title="Mini Clinical Data Platform")
    app.mount("/static", StaticFiles(directory=STATIC))

    @app.get("/", include_in_schema=False)
    def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/count")
    def count(question: Annotated[Question, Query()]):
        """How many patients match every filter? Counts under 10 are refused."""
        return answer(con.cursor(), question, ledger)

    @app.get("/steps")
    def steps(question: Annotated[Question, Query()]):
        """The same count, plus how each filter narrows it down."""
        return answer_in_steps(con.cursor(), question, ledger)

    @app.get("/research-question")
    def research_question():
        return {"question": RESEARCH_QUESTION.model_dump(exclude_defaults=True), **research}

    @app.get("/options")
    def names_to_pick():
        """Diagnoses, drugs and lab tests by name, for the page's menus."""
        return choices

    def saved(name):
        if not (out / name).exists():
            raise HTTPException(404, f"{name} has not been created yet")
        return json.loads((out / name).read_text())

    @app.get("/quality-report")
    def quality_report():
        return saved("report.json")

    @app.get("/bad-inputs")
    def bad_inputs():
        return saved("bad_inputs.json")

    return app
