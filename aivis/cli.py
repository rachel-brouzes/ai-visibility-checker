"""Command line: python -m aivis run | report | compare"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from .manual import ImportProblem, import_csv, write_template
from .providers import build_providers
from .report import build_report, compare
from .runner import load_yaml, read_rows, run

ROOT = Path(__file__).resolve().parent.parent


def find_latest_csv(folder: Path):
    """Newest CSV in the folder whose name contains 'answers' (Sheets names downloads after the sheet)."""
    if not folder.is_dir():
        return None
    cands = [p for p in folder.glob("*.csv") if "answers" in p.name.lower()]
    return max(cands, key=lambda p: p.stat().st_mtime) if cands else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aivis", description="Measure whether AI assistants recommend your business.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="ask the questions and write a report")
    r.add_argument("--providers", default="anthropic,openai", help="comma list: anthropic, openai, mock")
    r.add_argument("--config", default=str(ROOT / "config.yaml"))
    r.add_argument("--questions", default=str(ROOT / "questions.yaml"))
    r.add_argument("--run-id", help="reuse a run folder name to resume it")
    r.add_argument("--repeats", type=int, help="override repeats from config")
    r.add_argument("--max-calls", type=int, help="stop after this many API calls (cost guard)")
    r.add_argument("--workers", type=int, default=3)
    r.add_argument("--dry-run", action="store_true", help="show how many calls would be made, then stop")

    p = sub.add_parser("report", help="rebuild the report for an existing run")
    p.add_argument("run_dir")
    p.add_argument("--config", default=str(ROOT / "config.yaml"))

    t = sub.add_parser("template", help="write a blank CSV to fill in by hand (or give to an assistant)")
    t.add_argument("--sources", default="chatgpt,claude,perplexity,gemini,google_ai_mode")
    t.add_argument("--out", default="answers-template.csv")
    t.add_argument("--questions", default=str(ROOT / "questions.yaml"))

    m = sub.add_parser("import", help="score answers copied from AI apps (no API, no cost)")
    m.add_argument("csv_file", nargs="?", help="the CSV to score (omit when using --latest)")
    m.add_argument("--latest", action="store_true", help="use the newest answers*.csv in your Downloads folder")
    m.add_argument("--downloads", default=str(Path.home() / "Downloads"))
    m.add_argument("--open", action="store_true", help="open the report when done (Windows/Mac)")
    m.add_argument("--run-id")
    m.add_argument("--config", default=str(ROOT / "config.yaml"))
    m.add_argument("--questions", default=str(ROOT / "questions.yaml"))

    c = sub.add_parser("compare", help="compare two runs")
    c.add_argument("old_run_dir")
    c.add_argument("new_run_dir")

    args = ap.parse_args(argv)

    if args.cmd == "run":
        cfg = load_yaml(args.config)
        questions = load_yaml(args.questions)["questions"]
        names = [n.strip() for n in args.providers.split(",") if n.strip()]
        repeats = args.repeats or int(cfg.get("repeats", 3))
        n_calls = len(names) * len(questions) * repeats
        if args.dry_run:
            print(f"{len(questions)} questions x {len(names)} providers x {repeats} repeats = {n_calls} calls.")
            print("Each call runs web searches and is billed by the provider. Check their pricing first.")
            return 0
        try:
            providers = build_providers(cfg, names)
        except (RuntimeError, ValueError, KeyError) as e:
            print(f"Setup problem: {e}", file=sys.stderr)
            return 2
        run_id = args.run_id or datetime.now().strftime("%Y-%m-%d_%H%M")
        run_dir = ROOT / "results" / run_id
        print(f"Run folder: {run_dir}  ({n_calls} calls planned)")
        run(cfg, questions, providers, run_dir, repeats=repeats, workers=args.workers, max_calls=args.max_calls)
        out = build_report(run_dir, set(cfg["brand"]["domains"]), cfg["brand"])
        print(f"Report written: {out}")
        return 0

    if args.cmd == "template":
        qs = load_yaml(args.questions)["questions"]
        write_template(Path(args.out), qs, [x.strip() for x in args.sources.split(",") if x.strip()])
        print(f"Wrote {args.out}")
        return 0

    if args.cmd == "import":
        cfg = load_yaml(args.config)
        qs = load_yaml(args.questions)["questions"]
        run_id = args.run_id or ("manual-" + datetime.now().strftime("%Y-%m-%d_%H%M"))
        run_dir = ROOT / "results" / run_id
        if args.latest:
            found = find_latest_csv(Path(args.downloads))
            if not found:
                print(f"No answers*.csv found in {args.downloads}. Download Sam's finished sheet as CSV first.", file=sys.stderr)
                return 2
            print(f"Using: {found}")
            inbox = ROOT / "inbox"
            inbox.mkdir(exist_ok=True)
            csv_path = inbox / f"{datetime.now().strftime('%Y-%m-%d_%H%M')}_{found.name}"
            shutil.copy2(found, csv_path)  # keep a copy next to the results
        elif args.csv_file:
            csv_path = Path(args.csv_file)
        else:
            print("Give a CSV file, or use --latest.", file=sys.stderr)
            return 2
        try:
            n, warns = import_csv(csv_path, cfg, qs, run_dir)
        except ImportProblem as e:
            print(f"Import problem: {e}", file=sys.stderr)
            return 2
        for w in warns:
            print("WARNING:", w)
        out = build_report(run_dir, set(cfg["brand"]["domains"]), cfg["brand"])
        print(f"Imported {n} answers. Report written: {out}")
        if args.open:
            try:
                os.startfile(str(out))  # Windows
            except AttributeError:
                import subprocess
                subprocess.run(["open", str(out)], check=False)
        return 0

    if args.cmd == "report":
        cfg = load_yaml(args.config)
        out = build_report(Path(args.run_dir), set(cfg["brand"]["domains"]), cfg["brand"])
        print(f"Report written: {out}")
        return 0

    if args.cmd == "compare":
        old = read_rows(Path(args.old_run_dir) / "raw.jsonl")
        new = read_rows(Path(args.new_run_dir) / "raw.jsonl")
        print(compare(old, new))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
