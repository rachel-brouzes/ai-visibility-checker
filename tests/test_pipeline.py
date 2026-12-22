import json

from aivis.providers import MockProvider
from aivis.report import compare, render_markdown, summarize, wilson
from aivis.runner import load_yaml, read_rows, run
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _go(tmp_path, **kw):
    cfg = load_yaml(ROOT / "config.yaml")
    qs = load_yaml(ROOT / "questions.yaml")["questions"]
    run(cfg, qs, [MockProvider(**kw)], tmp_path, repeats=2, workers=2, log=lambda *_: None)
    return cfg, qs


def test_questions_are_valid():
    qs = load_yaml(ROOT / "questions.yaml")["questions"]
    ids = [q["id"] for q in qs]
    assert len(ids) == len(set(ids)), "duplicate question ids"
    for q in qs:
        if q["kind"] == "discovery":
            low = q["text"].lower()
            assert "fourth house" not in low and "fourthhouse" not in low and "brouzes" not in low, q["id"]
        assert q["kind"] in ("discovery", "branded")


def test_run_and_resume(tmp_path):
    cfg, qs = _go(tmp_path)
    rows = read_rows(tmp_path / "raw.jsonl")
    assert len(rows) == len(qs) * 2
    # second run with same dir asks nothing new
    run(cfg, qs, [MockProvider()], tmp_path, repeats=2, log=lambda *_: None)
    assert len(read_rows(tmp_path / "raw.jsonl")) == len(rows)


def test_failed_calls_are_retried(tmp_path):
    cfg = load_yaml(ROOT / "config.yaml")
    qs = load_yaml(ROOT / "questions.yaml")["questions"][:2]

    class Flaky(MockProvider):
        fail = True

        def ask(self, q):
            if Flaky.fail:
                raise RuntimeError("boom")
            return super().ask(q)

    run(cfg, qs, [Flaky()], tmp_path, repeats=1, log=lambda *_: None)
    assert all(r["error"] for r in read_rows(tmp_path / "raw.jsonl"))
    Flaky.fail = False
    run(cfg, qs, [Flaky()], tmp_path, repeats=1, log=lambda *_: None)
    ok = [r for r in read_rows(tmp_path / "raw.jsonl") if not r["error"]]
    assert len(ok) == 2


def test_branded_excluded_from_rate(tmp_path):
    _go(tmp_path)
    rows = read_rows(tmp_path / "raw.jsonl")
    s = summarize(rows)["providers"]["mock"]
    disc = [r for r in rows if r["kind"] == "discovery"]
    assert s["n"] == len(disc)


def test_report_flags_mock_and_has_ranges(tmp_path):
    _go(tmp_path)
    md = render_markdown(read_rows(tmp_path / "raw.jsonl"))
    assert "MOCK DATA" in md and "95% range" in md and "Branded checks" in md


def test_wilson_sanity():
    lo, hi = wilson(0, 10)
    assert lo == 0 and 0.2 < hi < 0.35
    lo, hi = wilson(5, 10)
    assert lo < 0.5 < hi
    assert wilson(0, 0) == (0.0, 0.0)


def test_compare_detects_real_change(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _go(a, brand_rate=0.0)
    _go(b, brand_rate=0.9, seed=3)
    out = compare(read_rows(a / "raw.jsonl"), read_rows(b / "raw.jsonl"))
    assert "up" in out
    out_same = compare(read_rows(a / "raw.jsonl"), read_rows(a / "raw.jsonl"))
    assert "no reliable change" in out_same
