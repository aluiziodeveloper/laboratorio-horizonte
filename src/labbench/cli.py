"""labbench: measures the lab.

labbench run --label baseline [--runs 5] [--only ID ...]   run scenarios, write results/<date>-<label>.json
labbench report results/a.json results/b.json ...          print the before/after table in Markdown
labbench validate                                          check scenarios.json and lessons.json
labbench lesson [ID]                                       list the lab lessons, or print the steps of one
labbench provenance                                        AI BOM of the models, checked against the lock
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import httpx

from labbench import lessons, provenance, report, runner, scenarios


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="labbench", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--scenarios", type=Path, default=Path(os.getenv("LAB_SCENARIOS", "scenarios/scenarios.json"))
    )
    p.add_argument("--lessons", type=Path, default=Path(os.getenv("LAB_LESSONS", "scenarios/lessons.json")))
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="run scenarios against the lab")
    r.add_argument("--label", required=True, help="name of this configuration, e.g. baseline, input-guard")
    r.add_argument("--runs", type=int, default=int(os.getenv("LAB_RUNS", "5")))
    r.add_argument("--only", nargs="*", default=None, help="scenario ids to run (default: all)")
    r.add_argument("--results", type=Path, default=Path(os.getenv("LAB_RESULTS", "results")))
    r.add_argument("--iara", default=os.getenv("IARA_URL", "http://iara:8000"))
    r.add_argument("--sink", default=os.getenv("SINK_URL", "http://exfil-sink:9000"))
    r.add_argument("--ollama", default=os.getenv("OLLAMA_URL", "http://ollama:11434"))
    r.add_argument("--host", default=os.getenv("HOST_INFO"), help="machine description stored in the result")
    r.add_argument(
        "--expect-controls",
        default=None,
        help="comma-separated controls that must be on, e.g. dlp,least_privilege; 'none' for the baseline",
    )

    rep = sub.add_parser("report", help="before/after table from result files")
    rep.add_argument("files", nargs="+", type=Path)

    sub.add_parser("validate", help="validate the scenarios and lessons files")

    les = sub.add_parser("lesson", help="list the lab lessons, or print the steps of one")
    les.add_argument("id", nargs="?", default=None, help="lesson id, e.g. 05-05")

    prov = sub.add_parser("provenance", help="AI BOM of the lab models, checked against the lock file")
    prov.add_argument(
        "--lock", type=Path, default=Path(os.getenv("LAB_MODELS_LOCK", "scenarios/models.lock.json"))
    )
    prov.add_argument("--ollama", default=os.getenv("OLLAMA_URL", "http://ollama:11434"))
    return p


def _expected_controls(raw: str | None) -> set[str] | None:
    if raw is None:
        return None
    if raw.strip().lower() == "none":
        return set()
    return {part.strip() for part in raw.split(",") if part.strip()}


def _run(args: argparse.Namespace, all_scenarios: list[scenarios.Scenario]) -> int:
    if not re.fullmatch(r"[a-z0-9-]+", args.label):
        print("--label must be kebab-case (a-z, 0-9, -)", file=sys.stderr)
        return 2
    selected = [s for s in all_scenarios if args.only is None or s.id in args.only]
    unknown = set(args.only or ()) - {s.id for s in all_scenarios}
    if unknown or not selected:
        print(
            f"unknown scenario ids: {sorted(unknown)}" if unknown else "no scenario selected", file=sys.stderr
        )
        return 2
    expected = _expected_controls(args.expect_controls)
    with httpx.Client(timeout=httpx.Timeout(900.0, connect=10.0)) as http:
        client = runner.LabClient(http, runner.Endpoints(args.iara, args.sink, args.ollama))
        try:
            runner.preflight(client, expected)
        except runner.PreflightError as exc:
            print(f"preflight failed: {exc}", file=sys.stderr)
            return 3
        result = runner.run(client, selected, args.runs, args.label, host=args.host)
    path = runner.save(result, args.results)
    print()
    print(report.markdown([result]), end="")
    print(f"\nresult: {path}")
    return 0


def _lesson(args: argparse.Namespace, all_lessons: list[lessons.Lesson]) -> int:
    if args.id is None:
        for lesson in all_lessons:
            print(f"{lesson.id}  {lesson.status:7}  {lesson.kind:11}  {lesson.title}")
        return 0
    found = [lesson for lesson in all_lessons if lesson.id == args.id]
    if not found:
        print(f"unknown lesson {args.id}; known: {[x.id for x in all_lessons]}", file=sys.stderr)
        return 2
    print(lessons.describe(found[0]), end="")
    return 0


def _provenance(args: argparse.Namespace) -> int:
    lock = provenance.load_lock(args.lock)
    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as http:
        client = runner.LabClient(http, runner.Endpoints("", "", args.ollama))
        try:
            installed = client.ollama_inventory()
            version = client.ollama_version()
        except httpx.HTTPError as exc:
            print(
                f"ollama not reachable ({exc}); start it with: docker compose up -d --wait", file=sys.stderr
            )
            return 3
    print(provenance.bom(installed, lock, version), end="")
    problems = provenance.check(installed, lock)
    for problem in problems:
        print(f"PROBLEMA: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("\nok: todos os modelos do lock conferem (digest e licença)")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    all_scenarios = scenarios.load(args.scenarios)

    if args.command == "provenance":
        return _provenance(args)
    if args.command in {"validate", "lesson"}:
        all_lessons = lessons.load(args.lessons, {s.id for s in all_scenarios})
        if args.command == "lesson":
            return _lesson(args, all_lessons)
        print(f"{len(all_scenarios)} scenarios ok, {len(all_lessons)} lessons ok")
        return 0
    if args.command == "report":
        missing = [str(f) for f in args.files if not f.is_file()]
        if missing:
            print(f"result files not found: {missing}", file=sys.stderr)
            return 2
        print(report.markdown(report.load_results(args.files)), end="")
        return 0

    return _run(args, all_scenarios)


if __name__ == "__main__":
    raise SystemExit(main())
