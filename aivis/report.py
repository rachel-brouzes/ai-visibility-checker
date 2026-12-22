"""Turn raw.jsonl into a plain-English report and a CSV.

Every rate is shown as "k of n" with a 95% Wilson confidence interval, because
AI answers are noisy and small samples fool people. A change only counts as
real if the intervals of two runs do not overlap.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path

from .detect import count_domains
from .runner import read_rows


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def fmt_rate(k: int, n: int) -> str:
    if n == 0:
        return "n/a"
    lo, hi = wilson(k, n)
    return f"{k} of {n} ({k / n:.0%}, 95% range {lo:.0%} to {hi:.0%})"


def _ok(rows):
    return [r for r in rows if not r.get("error")]


def summarize(rows: list[dict]) -> dict:
    """Aggregate discovery rows (branded controls are excluded)."""
    disc = [r for r in _ok(rows) if r.get("kind") == "discovery"]
    out: dict = {"providers": {}, "errors": len([r for r in rows if r.get("error")]), "total": len(rows)}
    by_provider = defaultdict(list)
    for r in disc:
        by_provider[r["provider"]].append(r)
    for prov, rs in by_provider.items():
        n = len(rs)
        mentioned = sum(r["analysis"]["mentioned"] for r in rs)
        cited = sum(r["analysis"]["cited"] for r in rs)
        retrieved = sum(r["analysis"]["retrieved"] for r in rs)
        ranks = [r["analysis"]["list_rank"] for r in rs if r["analysis"]["list_rank"]]
        by_aud = defaultdict(lambda: [0, 0])
        by_q = defaultdict(lambda: [0, 0, ""])
        for r in rs:
            by_aud[r["audience"]][1] += 1
            by_aud[r["audience"]][0] += r["analysis"]["mentioned"]
            q = by_q[r["question_id"]]
            q[1] += 1
            q[0] += r["analysis"]["mentioned"]
            q[2] = r["question"]
        out["providers"][prov] = {
            "model": rs[0].get("model", ""),
            "n": n,
            "mentioned": mentioned,
            "cited": cited,
            "retrieved": retrieved,
            "avg_rank": (sum(ranks) / len(ranks)) if ranks else None,
            "rank_n": len(ranks),
            "first": sum(1 for r in rs if r["analysis"].get("list_rank") == 1),
            "related": sum(r["analysis"]["related_mentioned"] for r in rs),
            "by_audience": {k: tuple(v) for k, v in by_aud.items()},
            "by_question": {k: tuple(v) for k, v in by_q.items()},
            "top_domains": count_domains([r["cited_urls"] for r in rs]).most_common(12),
        }
    return out


def render_markdown(rows: list[dict], title: str = "AI visibility report", brand_domains: set[str] | None = None) -> str:
    brand_domains = brand_domains or set()
    s = summarize(rows)
    lines = [f"# {title}", ""]
    if any(r.get("provider") == "mock" for r in rows):
        lines += [
            "> **MOCK DATA.** This run used a fake provider to test the pipeline. "
            "None of these numbers say anything about real AI assistants.",
            "",
        ]
    lines += [
        "Plain-English summary: for each AI, how often did a neutral question about "
        "wellness websites or SEO produce an answer that names or cites Fourth House Development?",
        "",
    ]
    if s["errors"]:
        lines += [f"**{s['errors']} of {s['total']} calls failed** and are excluded. Run again to retry them.", ""]
    for prov, d in s["providers"].items():
        lines += [
            f"## {prov} ({d['model']})",
            "",
            f"- **Named in the answer:** {fmt_rate(d['mentioned'], d['n'])}",
            f"- **Cited as a source:** {fmt_rate(d['cited'], d['n'])}",
            f"- **Appeared in search results at all:** {fmt_rate(d['retrieved'], d['n'])}",
        ]
        if d["first"]:
            lines.append(f"- **Listed first in a recommendation list:** {d['first']} of {d['n']} answers")
        if d["related"]:
            lines.append(f"- Sister business (Fourth House Yoga) appeared in {d['related']} answers. Not counted above.")
        lines += ["", "By audience:", ""]
        lines += ["| Audience | Named |", "|---|---|"]
        for aud, (k, n) in sorted(d["by_audience"].items()):
            lines.append(f"| {aud} | {fmt_rate(k, n)} |")
        lines += ["", "By question:", "", "| Question | Named |", "|---|---|"]
        for qid, (k, n, text) in sorted(d["by_question"].items()):
            lines.append(f"| {text} | {k} of {n} |")
        lines += ["", "Sources this AI cited most often (who is winning instead):", ""]
        for dom, c in d["top_domains"]:
            mark = " (us)" if dom in brand_domains else ""
            lines.append(f"- {dom}: {c} answers{mark}")
        lines.append("")

    branded = [r for r in _ok(rows) if r.get("kind") == "branded"]
    if branded:
        lines += [
            "## Branded checks (review by hand)",
            "",
            "These questions name us. They are not in the numbers above. Read each answer and mark "
            "whether it is accurate. A confident wrong answer matters more than a missing one.",
            "",
        ]
        for r in branded:
            ans = (r["answer"] or "").strip().replace("\n", " ")
            if len(ans) > 700:
                ans = ans[:700] + "..."
            lines += [f"**{r['provider']}** | {r['question']}", "", f"> {ans}", "", "- [ ] accurate  - [ ] partly wrong  - [ ] made things up", ""]
    lines += [
        "## How to read this",
        "",
        "- Results vary from run to run. Trust the range, not the single percentage.",
        "- This uses each company's developer API with web search, not the consumer apps. "
        "People using ChatGPT or Claude in the app can see different answers.",
        "- Run it monthly. A change only counts when the ranges of two runs do not overlap.",
        "",
    ]
    return "\n".join(lines)


def write_csv(rows: list[dict], path: Path) -> None:
    cols = ["ts", "provider", "model", "question_id", "audience", "kind", "repeat", "mentioned", "cited",
            "retrieved", "list_rank", "list_size", "related_mentioned", "error"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            a = r.get("analysis") or {}
            w.writerow([r.get("ts"), r.get("provider"), r.get("model"), r.get("question_id"), r.get("audience"),
                        r.get("kind"), r.get("repeat"), a.get("mentioned"), a.get("cited"), a.get("retrieved"),
                        a.get("list_rank"), a.get("list_size"), a.get("related_mentioned"), r.get("error")])


def build_report(run_dir: Path, brand_domains: set[str] | None = None, brand: dict | None = None) -> Path:
    """Writes report.md, report.html and results.csv. Returns the HTML path."""
    from .html_report import render_html

    rows = read_rows(run_dir / "raw.jsonl")
    md = render_markdown(rows, f"AI visibility report ({run_dir.name})", brand_domains)
    (run_dir / "report.md").write_text(md, encoding="utf-8")
    write_csv(rows, run_dir / "results.csv")
    brand = brand or {"names": [], "domains": sorted(brand_domains or [])}
    page = render_html(rows, f"AI visibility report ({run_dir.name})", brand, run_label=run_dir.name)
    out = run_dir / "report.html"
    out.write_text(page, encoding="utf-8")
    return out


def compare(old_rows: list[dict], new_rows: list[dict]) -> str:
    a, b = summarize(old_rows), summarize(new_rows)
    lines = ["# Comparison", ""]
    for prov in sorted(set(a["providers"]) & set(b["providers"])):
        o, n = a["providers"][prov], b["providers"][prov]
        for label, key in (("Named", "mentioned"), ("Cited", "cited")):
            lo1, hi1 = wilson(o[key], o["n"])
            lo2, hi2 = wilson(n[key], n["n"])
            overlap = not (lo2 > hi1 or lo1 > hi2)
            verdict = "no reliable change (ranges overlap)" if overlap else ("up" if n[key] / n["n"] > o[key] / o["n"] else "down")
            lines.append(
                f"- **{prov} / {label}:** {o[key]} of {o['n']} -> {n[key]} of {n['n']}: {verdict}"
            )
    if len(lines) == 2:
        lines.append("No provider appears in both runs.")
    lines.append("")
    return "\n".join(lines)
