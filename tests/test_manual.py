import csv
from pathlib import Path

import pytest

from aivis.manual import ImportProblem, import_csv, split_urls, write_template
from aivis.report import render_markdown
from aivis.runner import load_yaml, read_rows

ROOT = Path(__file__).resolve().parent.parent
CFG = load_yaml(ROOT / "config.yaml")
QS = load_yaml(ROOT / "questions.yaml")["questions"]


def _write(path, rows, header=("question_id", "source", "answer", "cited_urls", "date", "repeat")):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_split_urls():
    assert split_urls("https://a.com/x; https://b.com/y\nhttps://a.com/x") == ["https://a.com/x", "https://b.com/y"]
    assert split_urls("") == []
    assert split_urls("example.com/page") == ["example.com/page"]


def test_import_scores_with_same_detector(tmp_path):
    f = tmp_path / "a.csv"
    _write(f, [
        ["yoga-studio-web-1", "ChatGPT", "1. Wix\n2. Fourth House Development", "https://fourthhousedevelopment.com", "2026-12-15", ""],
        ["yoga-studio-web-1", "chatgpt", "Try Squarespace.", "https://squarespace.com", "", ""],
    ])
    n, warns = import_csv(f, CFG, QS, tmp_path / "run")
    rows = read_rows(tmp_path / "run" / "raw.jsonl")
    assert n == 2 and rows[0]["provider"] == "chatgpt"
    assert rows[0]["analysis"]["mentioned"] and rows[0]["analysis"]["cited"] and rows[0]["analysis"]["list_rank"] == 2
    assert not rows[1]["analysis"]["mentioned"]
    assert [r["repeat"] for r in rows] == [1, 2]
    assert "MOCK" not in render_markdown(rows)


def test_bad_rows_skipped_with_warnings(tmp_path):
    f = tmp_path / "a.csv"
    _write(f, [
        ["nope", "claude", "text", "", "", ""],
        ["yoga-seo", "claude", "", "", "", ""],
        ["yoga-seo", "claude", "real answer", "", "", ""],
    ])
    n, warns = import_csv(f, CFG, QS, tmp_path / "run")
    assert n == 1
    assert any("unknown question_id" in w for w in warns) and any("empty answer" in w for w in warns)
    assert any("not answered" in w for w in warns)


def test_missing_column_and_empty(tmp_path):
    f = tmp_path / "a.csv"
    _write(f, [["x", "y"]], header=("question_id", "source"))
    with pytest.raises(ImportProblem):
        import_csv(f, CFG, QS, tmp_path / "r1")
    g = tmp_path / "b.csv"
    _write(g, [])
    with pytest.raises(ImportProblem):
        import_csv(g, CFG, QS, tmp_path / "r2")


def test_template_round_trip(tmp_path):
    t = tmp_path / "t.csv"
    write_template(t, QS, ["chatgpt"])
    with open(t, encoding="utf-8") as f:
        assert len(list(csv.reader(f))) == len(QS) + 1


def test_find_latest_csv(tmp_path):
    import os, time
    from aivis.cli import find_latest_csv
    assert find_latest_csv(tmp_path / "nope") is None
    assert find_latest_csv(tmp_path) is None
    a = tmp_path / "answers old.csv"; a.write_text("x")
    other = tmp_path / "taxes.csv"; other.write_text("x")
    b = tmp_path / "Answers - Sheet1.csv"; b.write_text("x")
    os.utime(a, (time.time() - 100, time.time() - 100))
    assert find_latest_csv(tmp_path) == b
