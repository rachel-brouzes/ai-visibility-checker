from pathlib import Path

from aivis.html_report import _highlight, render_html
from aivis.providers import MockProvider
from aivis.report import build_report
from aivis.runner import load_yaml, read_rows, run

ROOT = Path(__file__).resolve().parent.parent
CFG = load_yaml(ROOT / "config.yaml")
QS = load_yaml(ROOT / "questions.yaml")["questions"]


def _rows(tmp_path):
    run(CFG, QS, [MockProvider()], tmp_path, repeats=2, log=lambda *_: None)
    return read_rows(tmp_path / "raw.jsonl")


def test_html_is_written_and_complete(tmp_path):
    _rows(tmp_path)
    out = build_report(tmp_path, set(CFG["brand"]["domains"]), CFG["brand"])
    page = out.read_text(encoding="utf-8")
    assert out.name == "report.html" and (tmp_path / "report.md").exists() and (tmp_path / "results.csv").exists()
    for part in ["How often AI named you", "By audience", "Question by question", "Read the answers",
                 "Who shows up instead", "What AI says about you", "Mock data", "<details>"]:
        assert part in page, part
    assert "<script" not in page  # fully static


def test_answer_text_is_escaped():
    rows = [{
        "provider": "chatgpt", "model": "manual", "question_id": "q", "audience": "yoga", "kind": "discovery",
        "question": "Who builds sites?", "repeat": 1, "ts": "2026-12-14",
        "answer": "<script>alert(1)</script> Try Fourth House Development",
        "cited_urls": ["https://x.com/\"><img src=x>"], "retrieved_urls": [], "searches": [], "error": None,
        "analysis": {"mentioned": True, "cited": False, "retrieved": False, "list_rank": None, "list_size": 0,
                     "related_mentioned": False, "cited_domains": []},
    }]
    page = render_html(rows, "t", CFG["brand"])
    assert "<script>alert" not in page and "&lt;script&gt;" in page
    assert '"><img' not in page
    assert "<mark>Fourth House Development</mark>" in page


def test_highlight_multiword_and_domain():
    h = _highlight("see fourthhousedevelopment.com or Fourth  House Development", ["Fourth House Development"],
                   ["fourthhousedevelopment.com"])
    assert h.count("<mark>") == 2


def test_handles_no_rows():
    page = render_html([], "empty", CFG["brand"])
    assert "<html" in page
