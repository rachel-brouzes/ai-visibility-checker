"""Run questions against providers and append every result to raw.jsonl.

Runs are resumable: if you stop halfway, run again with the same --run-id and
only the missing questions are asked.
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .detect import Entity, analyze


def load_yaml(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def read_rows(raw_path: Path) -> list[dict]:
    if not raw_path.exists():
        return []
    rows = []
    with open(raw_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def plan(questions: list[dict], providers: list, repeats: int, done: set[tuple]) -> list[tuple]:
    todo = []
    for p in providers:
        for q in questions:
            for r in range(1, repeats + 1):
                key = (p.name, q["id"], r)
                if key not in done:
                    todo.append((p, q, r))
    return todo


def run(
    cfg: dict,
    questions: list[dict],
    providers: list,
    run_dir: Path,
    repeats: int | None = None,
    workers: int = 3,
    max_calls: int | None = None,
    log=print,
) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    raw_path = run_dir / "raw.jsonl"
    repeats = repeats or int(cfg.get("repeats", 3))
    brand = Entity.from_config(cfg.get("brand"))
    related = Entity.from_config(cfg.get("related"))

    existing = read_rows(raw_path)
    # Failed calls are retried on the next run; successful ones are kept.
    done = {(r["provider"], r["question_id"], r["repeat"]) for r in existing if not r.get("error")}
    todo = plan(questions, providers, repeats, done)
    if max_calls is not None and len(todo) > max_calls:
        log(f"Capping at {max_calls} calls ({len(todo)} were planned).")
        todo = todo[:max_calls]

    (run_dir / "meta.json").write_text(
        json.dumps(
            {
                "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "repeats": repeats,
                "providers": {p.name: getattr(p, "model", "") for p in providers},
                "questions": len(questions),
                "config": cfg,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    lock = threading.Lock()
    counter = {"n": 0}

    def work(item):
        p, q, r = item
        row = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "provider": p.name,
            "model": getattr(p, "model", ""),
            "question_id": q["id"],
            "audience": q.get("audience", ""),
            "kind": q.get("kind", "discovery"),
            "question": q["text"],
            "repeat": r,
        }
        try:
            ans = p.ask(q["text"])
            a = analyze(ans.text, ans.cited_urls, ans.retrieved_urls, brand, related)
            row.update(
                {
                    "answer": ans.text,
                    "cited_urls": ans.cited_urls,
                    "retrieved_urls": ans.retrieved_urls,
                    "searches": ans.searches,
                    "analysis": a.to_dict(),
                    "error": None,
                }
            )
        except Exception as e:  # keep going, record the failure
            row["error"] = str(e)[:500]
        with lock:
            with open(raw_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            counter["n"] += 1
            flag = "ERROR" if row.get("error") else ("mentioned" if row["analysis"]["mentioned"] else "-")
            log(f"[{counter['n']}/{len(todo)}] {p.name} {q['id']} #{r}: {flag}")

    if todo:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            list(ex.map(work, todo))
    else:
        log("Nothing to do: every planned call is already in raw.jsonl.")
    return raw_path
