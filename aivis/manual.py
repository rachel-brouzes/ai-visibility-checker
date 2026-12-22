"""Manual mode: score answers that a person (or an assistant such as Sam)
copied out of ChatGPT, Claude, Perplexity, Gemini, etc. No API keys, no cost.

Input is a CSV with these columns (header row required):

    question_id   id from questions.yaml (required)
    source        which AI it came from, e.g. chatgpt, claude, perplexity (required)
    answer        the full answer text, copied exactly (required)
    cited_urls    links shown as sources, separated by spaces, semicolons or newlines (optional)
    date          YYYY-MM-DD the question was asked (optional)
    repeat        1, 2, 3 ... if the same question was asked more than once (optional)

The counting is done by the same tested detector the API mode uses.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .detect import Entity, analyze

REQUIRED = {"question_id", "source", "answer"}


class ImportProblem(Exception):
    pass


def split_urls(cell: str) -> list[str]:
    urls = re.findall(r"https?://[^\s;,<>\"')\]]+", cell or "")
    # also accept bare domains like example.com/page when no scheme was given
    if not urls:
        urls = [u for u in re.split(r"[\s;,]+", (cell or "").strip()) if "." in u]
    seen, out = set(), []
    for u in urls:
        u = u.rstrip(".")
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def import_csv(csv_path: Path, cfg: dict, questions: list[dict], run_dir: Path) -> tuple[int, list[str]]:
    """Returns (rows_written, warnings). Raises ImportProblem on a bad file."""
    qmap = {q["id"]: q for q in questions}
    brand = Entity.from_config(cfg.get("brand"))
    related = Entity.from_config(cfg.get("related"))

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = {c.strip().lower() for c in (reader.fieldnames or [])}
        missing = REQUIRED - cols
        if missing:
            raise ImportProblem(f"CSV is missing column(s): {', '.join(sorted(missing))}")
        rows_in = [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in reader]

    warnings: list[str] = []
    counts: dict[tuple, int] = {}
    out_rows = []
    for i, r in enumerate(rows_in, start=2):  # row 1 is the header
        qid = r["question_id"].strip()
        src = r["source"].strip().lower()
        ans = r["answer"].strip()
        if not qid and not src and not ans:
            continue
        if qid not in qmap:
            warnings.append(f"row {i}: unknown question_id '{qid}', skipped")
            continue
        if not src:
            warnings.append(f"row {i}: no source, skipped")
            continue
        if not ans:
            warnings.append(f"row {i}: empty answer for {qid} / {src}, skipped (do not leave blanks; ask again)")
            continue
        key = (src, qid)
        counts[key] = counts.get(key, 0) + 1
        rep = int(r["repeat"]) if r.get("repeat", "").strip().isdigit() else counts[key]
        urls = split_urls(r.get("cited_urls", ""))
        a = analyze(ans, urls, urls, brand, related)
        q = qmap[qid]
        out_rows.append(
            {
                "ts": (r.get("date", "").strip() or datetime.now(timezone.utc).date().isoformat()),
                "provider": src,
                "model": "manual",
                "question_id": qid,
                "audience": q.get("audience", ""),
                "kind": q.get("kind", "discovery"),
                "question": q["text"],
                "repeat": rep,
                "answer": ans,
                "cited_urls": urls,
                "retrieved_urls": urls,
                "searches": [],
                "analysis": a.to_dict(),
                "error": None,
            }
        )

    if not out_rows:
        raise ImportProblem("No usable rows found. " + (warnings[0] if warnings else ""))

    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "raw.jsonl", "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    (run_dir / "meta.json").write_text(
        json.dumps({"mode": "manual", "source_file": csv_path.name, "rows": len(out_rows)}, indent=2), encoding="utf-8"
    )

    # Coverage warning: which discovery questions are missing for each source.
    disc = {q["id"] for q in questions if q.get("kind", "discovery") == "discovery"}
    for src in sorted({r["provider"] for r in out_rows}):
        have = {r["question_id"] for r in out_rows if r["provider"] == src}
        gap = sorted(disc - have)
        if gap:
            warnings.append(f"{src}: {len(gap)} discovery question(s) not answered: {', '.join(gap)}")
    return len(out_rows), warnings


def write_template(path: Path, questions: list[dict], sources: list[str]) -> None:
    """A ready-to-fill CSV: one row per question per source."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "source", "question (for reference, ignored)", "answer", "cited_urls", "date", "repeat"])
        for s in sources:
            for q in questions:
                w.writerow([q["id"], s, q["text"], "", "", "", ""])
