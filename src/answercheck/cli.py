"""The answercheck command.

Exit codes, so a release script can act on them:
  0  nothing got worse
  1  the new version is worse, or a critical question broke
  2  there is no result to trust: a mistake in a file, or too many failed requests
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import webbrowser
from dataclasses import replace
from pathlib import Path

from .judge_check import check_judge
from .marking import start_marking
from .marks import Marks
from .report import write_report
from .runner import RunStopped, judge_again, run_suite
from .suite import SuiteError, load_suite
from .summary import compare_runs, summarise

RUNS, MARKS, REPORTS = Path("runs"), Path("marks"), Path("reports")


class Problem(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    try:
        return args.do(args)
    except (Problem, SuiteError, RunStopped, ValueError) as e:
        print(e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="answercheck", description="Tests an AI chatbot and shows how far each score can be trusted.")
    commands = parser.add_subparsers(required=True, metavar="command")

    run = commands.add_parser("run", help="ask every question and mark the answers")
    run.add_argument("suite", help="the questions file")
    run.add_argument("--name", required=True, help="what to call this version, such as before or new-prompt")
    run.add_argument("--url", help="test the chatbot at this address instead of the one in the file")
    run.add_argument("--repeats", type=int, default=1, help="ask each question this many times (default 1)")
    run.add_argument("--only", nargs="+", metavar="ID", help="ask only these questions")
    run.add_argument("--replace", action="store_true", help="overwrite an earlier run with the same name")
    run.set_defaults(do=_run)

    again = commands.add_parser("judge-again", help="mark a run's saved answers again, after changing the judge or an expected answer")
    again.add_argument("run")
    again.add_argument("suite", help="the questions file")
    again.set_defaults(do=_judge_again)

    mark = commands.add_parser("mark", help="mark answers yourself, to find out how good the judge is")
    mark.add_argument("run")
    mark.add_argument("--port", type=int, default=8765)
    mark.set_defaults(do=_mark)

    compare = commands.add_parser("compare", help="is the new version better than the old one?")
    compare.add_argument("old")
    compare.add_argument("new")
    compare.set_defaults(do=_compare)

    report = commands.add_parser("report", help="write the results as a web page")
    report.add_argument("run")
    report.add_argument("--against", metavar="RUN", help="an earlier run to compare with")
    report.set_defaults(do=_report)

    test_judge = commands.add_parser("test-judge", help="test the judge on answers known to be right or wrong")
    test_judge.add_argument("file")
    test_judge.set_defaults(do=_test_judge)
    return parser


def _run(args) -> int:
    suite = load_suite(args.suite)
    if args.url:
        suite = replace(suite, target=replace(suite.target, url=args.url))
    if args.only:
        if unknown := set(args.only) - {c.id for c in suite.cases}:
            raise Problem(f"There is no question called “{sorted(unknown)[0]}”.")
        suite = replace(suite, cases=[c for c in suite.cases if c.id in args.only])
    if args.repeats < 1:
        raise Problem("--repeats has to be 1 or more.")
    path = _run_path(args.name)
    if path.exists() and not args.replace:
        raise Problem(f"There is already a run called “{args.name}”. Pick another name, or add --replace.")

    run = run_suite(suite, args.name, repeats=args.repeats, progress=_progress)
    return _save_and_sum_up(run, path)


def _judge_again(args) -> int:
    run = judge_again(load_suite(args.suite), _load_run(args.run), progress=_progress)
    return _save_and_sum_up(run, _run_path(args.run))


def _progress(result: dict, done: int, total: int) -> None:
    sign = {True: "right", False: "WRONG", None: "failed" if result["error"] else "unmarked"}[result["right"]]
    why = result["error"] or result["judge_error"] or "; ".join(result["problems"])
    print(f"{done:>3}/{total}  {sign:<8}  {result['id']}{'  ' + why if why else ''}", flush=True)


def _save_and_sum_up(run: dict, path: Path) -> int:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")
    marks = _marks(run)
    marks.note(run)
    summary = summarise(run, marks)
    print()
    _print_summary(summary)
    print(f"\nSaved to {path}")
    return 2 if summary["too_many_failed"] else 1 if summary["critical"] else 0


def _mark(args) -> int:
    run = _load_run(args.run)
    marks = _marks(run)
    try:
        server, url = start_marking(run, marks, args.port)
    except OSError as e:
        raise Problem(f"Port {args.port} is in use. Try --port {args.port + 1}.") from e
    print(f"Mark the answers at {url}\nPress Ctrl+C here when you are done. Every mark is saved straight away.")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.shutdown()
    print()
    _print_summary(summarise(run, marks))
    return 0


def _compare(args) -> int:
    old, new = _load_run(args.old), _load_run(args.new)
    if old["suite"] != new["suite"]:
        raise Problem(f"These runs use different questions: “{old['suite']}” and “{new['suite']}”.")
    marks = _marks(new)
    c, summary = compare_runs(old, new, marks), summarise(new, marks)
    print(f"{c['verdict'].capitalize()}.")
    print(f"{abs(c['change']) * 100:.0f} points {'lower' if c['change'] < 0 else 'higher'} on {c['compared']} shared questions. A gap this big would happen by luck {_chance(c['chance'])} of the time.")
    for label, ids in (("Got worse", c["fell"]), ("Got better", c["rose"])):
        if ids:
            print(f"{label}: {', '.join(ids)}")
    if c["skipped"]:
        print(f"Left out {c['skipped']} questions that were not the same in both runs, or not marked.")
    if not c["same_judge"]:
        print("The two runs used different judges, so part of the gap may come from that.")
    _print_blockers(summary)
    return 2 if summary["too_many_failed"] else 1 if c["verdict"] == "worse" or summary["critical"] else 0


def _report(args) -> int:
    run = _load_run(args.run)
    against = _load_run(args.against) if args.against else None
    print(f"Wrote {write_report(run, _marks(run), REPORTS / f'{args.run}.html', against)}")
    return 0


def _test_judge(args) -> int:
    results = check_judge(args.file, lambda r: print("." if r["said"] == r["right"] else "x", end="", flush=True))
    print()
    for right, verb in ((True, "Passed"), (False, "Caught")):
        own = [r for r in results if r["right"] is right and r["said"] is not None]
        print(f"{verb} {sum(r['said'] == right for r in own)} of {len(own)} {'right' if right else 'wrong'} answers.")
    if misses := [r for r in results if r["said"] is not None and r["said"] != r["right"]]:
        print("\nMissed")
        for r in misses:
            print(f"  {r['id']}  {'marked a right answer wrong' if r['right'] else 'let through: ' + r['mistake']}\n      {r['why']}")
    if unread := [r for r in results if r["said"] is None]:
        print(f"\nNo verdict for {len(unread)}: {unread[0]['why']}")
    return 2 if len(unread) == len(results) else 0


def _print_summary(s: dict) -> None:
    score, raw = s["score"], s["raw"]
    if score["value"] is None:
        print(f"No score yet. {score['reason']}")
    else:
        print(f"Between {score['low'] * 100:.0f} and {score['high'] * 100:.0f} in 100 answers are right, most likely {score['value'] * 100:.0f}.")
    if raw["marked"]:
        print(f"The judge passed {raw['right']} of {raw['marked']}.")
    for k in s["kinds"]:
        print(f"  {k['label']:<28}{k['right']:>3} of {k['marked']}")
    if s["unmarked"]:
        print(f"{s['unmarked']} answers could not be marked by the judge.")
    _print_blockers(s)


def _print_blockers(s: dict) -> None:
    if s["critical"]:
        print(f"Critical questions broken: {', '.join(s['critical'])}")
    if s["failed"]:
        print(f"The chatbot failed to answer {s['failed']} of {s['answers']} questions{', which is too many to trust this run' if s['too_many_failed'] else ''}.")


def _chance(p: float) -> str:
    return "less than 1%" if p < 0.01 else f"{p * 100:.0f}%"


def _run_path(name: str) -> Path:
    if not re.fullmatch(r"[\w.-]+", name):
        raise Problem("A run name can only use letters, numbers, dots, dashes and underscores.")
    return RUNS / f"{name}.json"


def _load_run(name: str) -> dict:
    path = _run_path(name)
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in RUNS.glob("*.json"))) or "none yet"
        raise Problem(f"There is no run called “{name}”. Runs so far: {known}.")
    return json.loads(path.read_text(encoding="utf-8"))


def _marks(run: dict) -> Marks:
    return Marks(MARKS / f"{re.sub(r'[^a-z0-9]+', '-', run['suite'].lower()).strip('-')}.json")
