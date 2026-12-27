#!/usr/bin/env python3
"""Mini Clinical Data Platform.

  python run.py pipeline --data FOLDER     clean, make private, answer the research question
  python run.py ask --drug metformin ...   ask your own question
  python run.py break --data FOLDER        feed the pipeline bad inputs and show its response
  python run.py serve                      web page and query API on http://localhost:8000
"""
import argparse
import sys

from pydantic import ValidationError

from clinical import breaktest, pipeline
from clinical.ingest import InputError
from clinical.privacy import PrivacyError
from clinical.query import Question, answer


def show_report(report):
    for f in report["files"]:
        print(f"\n{f['file']}: {f['read']:,} read, {f['kept']:,} kept, {f['read'] - f['kept']:,} removed")
        for reason, n in f["removed"].items():
            print(f"    removed        {n:>9,}  {reason}")
        for r in report["rules"]:
            if r["file"] + ".csv" == f["file"] and r["rows"]:
                print(f"    {r['action']:<14} {r['rows']:>9,}  {r['rule']}")
    print(f"\nLeak check {report['leak_check']}")
    result = report["research_answer"]
    print("\nPatients aged 18+ at first metformin, with type 2 diabetes, and an HbA1c above 5.7% on a later day:")
    print(f"    {result.get('count', result.get('reason'))}")
    print(f"\nFinished in {report['seconds']}s")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    for name in ("pipeline", "break"):
        p = commands.add_parser(name)
        p.add_argument("--data", required=True, help="folder with the four CSV files")
        p.add_argument("--key-file", default=".secret/pseudonym.key")
        p.add_argument("--out", default="output")
    p = commands.add_parser("ask")
    p.add_argument("--out", default="output")
    for name in ("diagnosis", "drug", "lab", "without-diagnosis", "without-drug", "without-lab"):
        p.add_argument(f"--{name}", action="append", default=[], help="repeat for several")
    p.add_argument("--gender")
    p.add_argument("--above", type=float)
    p.add_argument("--below", type=float)
    for name in ("min-age", "max-age", "within-days"):
        p.add_argument(f"--{name}", type=int)
    p.add_argument("--lab-after-drug", action="store_true")
    p = commands.add_parser("serve")
    p.add_argument("--out", default="output")
    p.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    try:
        if args.command == "pipeline":
            show_report(pipeline.run(args.data, args.out, args.key_file))
        elif args.command == "break":
            return 0 if breaktest.run(args.data, args.out, args.key_file) else 1
        elif args.command == "ask":
            fields = {k: v for k, v in vars(args).items() if k in Question.model_fields}
            with pipeline.open_clean(args.out) as con:
                print(answer(con, Question(**fields)))
        else:
            import uvicorn
            from clinical.api import create_app
            uvicorn.run(create_app(args.out), host="127.0.0.1", port=args.port)
    except (InputError, PrivacyError) as error:
        sys.exit(f"Stopped: {error}")
    except ValidationError as error:
        sys.exit("Question not valid: " + "; ".join(e["msg"] for e in error.errors()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
