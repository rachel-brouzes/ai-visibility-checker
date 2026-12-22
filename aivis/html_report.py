"""A self-contained HTML version of the report.

One file, no external scripts, fonts or images, so it opens offline and can be
emailed or attached as is. Every piece of answer text is HTML-escaped because it
comes from AI output and must never be trusted as markup.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict
from datetime import datetime

from .detect import count_domains
from .report import summarize, wilson

PROVIDER_LABELS = {
    "chatgpt": "ChatGPT",
    "openai": "OpenAI (API)",
    "anthropic": "Claude (API)",
    "claude": "Claude",
    "gemini": "Gemini",
    "google_ai_mode": "Google AI Mode",
    "google_ai_mode_signed_in": "Google AI Mode (signed in)",
    "perplexity": "Perplexity",
    "mock": "Mock data",
}

AUDIENCE_LABELS = {
    "yoga": "Yoga studios and teachers",
    "trainer": "Trainers and gyms",
    "coach": "Coaches and nutrition",
    "practitioner": "Practitioners and retreats",
    "general": "General buying questions",
    "local": "San Diego",
    "brand": "Branded",
}


def _e(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _label(p: str) -> str:
    return PROVIDER_LABELS.get(p, p.replace("_", " ").title())


def _pct(k: int, n: int) -> float:
    return 0.0 if n == 0 else 100.0 * k / n


def _highlight(text: str, names: list[str], domains: list[str]) -> str:
    """Escape the text, then wrap brand mentions in <mark>."""
    out = _e(text)
    terms = [n for n in names if n] + [d for d in domains if d]
    if not terms:
        return out
    pats = []
    for t in sorted(terms, key=len, reverse=True):
        parts = [re.escape(html.escape(p)) for p in t.split()]
        pats.append(r"\s+".join(parts))
    rx = re.compile("(" + "|".join(pats) + ")", re.IGNORECASE)
    return rx.sub(r"<mark>\1</mark>", out)


_TRACKING = re.compile(r"([?&])(utm_[a-z]+|ref|ved|ictx|sa|atvm)=[^&#]*", re.IGNORECASE)


def _clean_url(u: str) -> str:
    """Drop tracking parameters so sources are readable."""
    u = _TRACKING.sub(r"\1", u or "")
    u = re.sub(r"[?&]+$", "", re.sub(r"\?&+", "?", re.sub(r"&&+", "&", u)))
    return u


def _sources(urls: list[str]) -> str:
    seen, out = set(), []
    for u in urls:
        c = _clean_url(u)
        if c and c not in seen:
            seen.add(c)
            out.append(_e(c))
    return ", ".join(out[:12]) or "none shown"


def _bar(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    p = _pct(k, n)
    return (
        f'<div class="bar" role="img" aria-label="{k} of {n}, 95% range {lo:.0%} to {hi:.0%}">'
        f'<span class="range" style="left:{lo * 100:.1f}%;width:{max(0.6, (hi - lo) * 100):.1f}%"></span>'
        f'<span class="fill" style="width:{p:.1f}%"></span></div>'
    )


def _cell(row: dict | None) -> str:
    if row is None:
        return '<td class="na">not asked</td>'
    a = row["analysis"]
    if a["mentioned"]:
        rank = ", listed first" if a.get("list_rank") == 1 else ""
        cite = " + cited" if a["cited"] else ""
        return f'<td class="hit">Named{_e(rank)}{cite}</td>'
    if a["cited"]:
        return '<td class="part">Cited only</td>'
    return '<td class="miss">Not named</td>'


CSS = """
:root{--ink:#241a22;--muted:#6b5d66;--line:#e7dfe3;--bg:#fbf8f6;--card:#fff;--accent:#c8902d;--accent-soft:#f3e3c3;
--plum:#3a2433;--hit:#2f7d4f;--hit-bg:#e5f3ea;--miss:#9a8d94;--miss-bg:#f4f0f2;--part-bg:#fbf0d9}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:32px 22px 60px}
header{background:var(--plum);color:#fbeee2;padding:34px 0 30px}
header .wrap{padding-top:0;padding-bottom:0}
.eyebrow{color:var(--accent);font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;margin:0 0 6px}
h1{font-size:30px;margin:0 0 8px;line-height:1.2}h2{font-size:22px;margin:42px 0 6px}h3{font-size:17px;margin:0 0 8px}
.sub{color:#e4cfc7;margin:0}.lede{color:var(--muted);margin:0 0 18px}
.banner{background:#fff4d6;border:1px solid #e9cf86;border-radius:8px;padding:12px 16px;margin:22px 0 0;font-weight:600}
.warn{background:#fdecec;border:1px solid #f0b9b9;border-radius:8px;padding:12px 16px;margin:18px 0 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin-top:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px}
.big{font-size:34px;font-weight:700;line-height:1.1;margin:4px 0 2px}
.big small{font-size:15px;color:var(--muted);font-weight:500}
.meta{color:var(--muted);font-size:14px;margin:0}
.bar{position:relative;height:12px;background:var(--miss-bg);border-radius:6px;margin:12px 0 6px;overflow:hidden}
.bar .fill{position:absolute;left:0;top:0;bottom:0;background:var(--accent);border-radius:6px}
.bar .range{position:absolute;top:3px;bottom:3px;background:var(--accent-soft);border-radius:3px}
.stats{display:flex;gap:18px;flex-wrap:wrap;font-size:14px;color:var(--muted);margin-top:8px}
.stats b{color:var(--ink)}
table{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border:1px solid var(--line);
border-radius:10px;overflow:hidden;font-size:14px;margin-top:14px}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}
th{background:#f6f0ee;font-weight:600;color:var(--plum)}tr:last-child td{border-bottom:0}
td.hit{background:var(--hit-bg);color:var(--hit);font-weight:600}td.miss{color:var(--miss)}
td.hit,td.miss,td.part,td.na{white-space:nowrap}
td.part{background:var(--part-bg)}td.na{color:#bbb;font-style:italic}
.scroll{overflow-x:auto}
details{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-top:10px}
summary{cursor:pointer;padding:14px 18px;font-weight:600;list-style:none;display:flex;justify-content:space-between;gap:12px}
summary::-webkit-details-marker{display:none}
summary .tag{flex-shrink:0;align-self:flex-start;font-size:13px;font-weight:600;padding:2px 10px;border-radius:20px;white-space:nowrap;background:var(--miss-bg);color:var(--muted)}
summary .tag.on{background:var(--hit-bg);color:var(--hit)}
details[open] summary{border-bottom:1px solid var(--line)}
.answers{padding:6px 18px 16px}
.answer{border-top:1px dashed var(--line);padding:12px 0}.answer:first-child{border-top:0}
.answer h4{margin:0 0 6px;font-size:14px;color:var(--plum)}
.answer .text{white-space:pre-wrap;font-size:14px;max-height:260px;overflow:auto;background:#fcfaf9;border-radius:6px;padding:10px 12px}
.answer .src{font-size:13px;color:var(--muted);margin-top:6px;word-break:break-all}
mark{background:#ffe08a;padding:0 2px;border-radius:3px}
ul.domains{columns:2;padding-left:18px;font-size:14px;margin:8px 0 0}
.us{color:var(--hit);font-weight:700}
.howto{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 22px;margin-top:14px;font-size:15px}
.howto li{margin:4px 0}
footer{color:var(--muted);font-size:13px;margin-top:40px}
@media (max-width:600px){h1{font-size:24px}ul.domains{columns:1}.big{font-size:28px}}
@media print{header{background:#fff;color:var(--ink)}.sub{color:var(--muted)}details{break-inside:avoid}details:not([open]) .answers{display:none}}
"""


def render_html(rows: list[dict], title: str, brand: dict | None = None, run_label: str = "") -> str:
    brand = brand or {}
    names = list(brand.get("names", []))
    domains = [d.lower() for d in brand.get("domains", [])]
    ok = [r for r in rows if not r.get("error")]
    errors = len(rows) - len(ok)
    s = summarize(rows)
    providers = list(s["providers"].keys())
    disc = [r for r in ok if r.get("kind") == "discovery"]
    branded = [r for r in ok if r.get("kind") == "branded"]
    dates = sorted({str(r.get("ts", ""))[:10] for r in ok if r.get("ts")})
    date_txt = dates[0] if len(dates) == 1 else (f"{dates[0]} to {dates[-1]}" if dates else "")
    is_mock = any(r.get("provider") == "mock" for r in rows)

    out = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="robots" content="noindex">',
        f"<title>{_e(title)}</title><style>{CSS}</style></head><body>",
        '<header><div class="wrap"><p class="eyebrow">AI visibility report</p>',
        f"<h1>{_e(names[0] if names else 'Your business')}</h1>",
        f'<p class="sub">{_e(date_txt)} &middot; {len(disc)} answers to neutral questions across '
        f"{len(providers)} assistant{'s' if len(providers) != 1 else ''}</p>",
        "</div></header><main class=\"wrap\">",
    ]
    if is_mock:
        out.append('<div class="banner">Mock data. This run used a fake provider to test the tool. '
                   "These numbers say nothing about real AI assistants.</div>")
    if errors:
        out.append(f'<div class="warn">{errors} of {len(rows)} calls failed and are left out. Run again to retry them.</div>')

    # Headline cards
    out.append("<h2>How often AI named you</h2>")
    out.append('<p class="lede">Each bar is the share of neutral questions (ones that never mention you) where the '
               "assistant named your business. The pale band is the 95% range: with this many questions, "
               "the true rate is likely somewhere inside it.</p>")
    out.append('<div class="cards">')
    for p in providers:
        d = s["providers"][p]
        n, k = d["n"], d["mentioned"]
        lo, hi = wilson(k, n)
        rank = f"<span>Listed first <b>{d['first']}</b></span>" if d.get("first") else ""
        out.append(
            f'<div class="card"><h3>{_e(_label(p))}</h3>'
            f'<div class="big">{k} <small>of {n} answers</small></div>'
            f"{_bar(k, n)}"
            f'<p class="meta">{_pct(k, n):.0f}% named &middot; likely range {lo:.0%} to {hi:.0%}</p>'
            f'<div class="stats"><span>Cited your site <b>{d["cited"]}</b></span>{rank}</div></div>'
        )
    out.append("</div>")

    # Audience table
    auds = sorted({r.get("audience", "") for r in disc})
    if auds:
        out.append("<h2>By audience</h2>")
        out.append('<p class="lede">Where you show up, and where you are missing.</p>')
        out.append('<div class="scroll"><table><thead><tr><th>Audience</th>'
                   + "".join(f"<th>{_e(_label(p))}</th>" for p in providers) + "</tr></thead><tbody>")
        for a in auds:
            cells = []
            for p in providers:
                k, n = s["providers"][p]["by_audience"].get(a, (0, 0))
                cls = "hit" if n and k / n >= 0.5 else ("part" if k else "miss")
                cells.append(f'<td class="{cls}">{k} of {n}</td>' if n else '<td class="na">none</td>')
            out.append(f"<tr><td>{_e(AUDIENCE_LABELS.get(a, a))}</td>{''.join(cells)}</tr>")
        out.append("</tbody></table></div>")

    # Question matrix
    by_q: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    qtext: dict[str, str] = {}
    for r in disc:
        by_q[r["question_id"]][r["provider"]].append(r)
        qtext[r["question_id"]] = r["question"]
    if by_q:
        out.append("<h2>Question by question</h2>")
        out.append('<p class="lede">Every question, every assistant. "Listed first" means you were the top '
                   "recommendation in the answer.</p>")
        out.append('<div class="scroll"><table><thead><tr><th>Question</th>'
                   + "".join(f"<th>{_e(_label(p))}</th>" for p in providers) + "</tr></thead><tbody>")
        for qid in sorted(by_q, key=lambda q: qtext[q]):
            cells = []
            for p in providers:
                rs = by_q[qid].get(p, [])
                if len(rs) > 1:
                    k = sum(x["analysis"]["mentioned"] for x in rs)
                    cls = "hit" if k else "miss"
                    cells.append(f'<td class="{cls}">Named {k} of {len(rs)}</td>')
                else:
                    cells.append(_cell(rs[0] if rs else None))
            out.append(f"<tr><td>{_e(qtext[qid])}</td>{''.join(cells)}</tr>")
        out.append("</tbody></table></div>")

        # Expandable answers
        out.append("<h2>Read the answers</h2>")
        out.append('<p class="lede">Open a question to see exactly what each assistant said and which sources it '
                   "showed. Your name is highlighted.</p>")
        for qid in sorted(by_q, key=lambda q: qtext[q]):
            rs_all = [x for p in providers for x in by_q[qid].get(p, [])]
            hits = sum(x["analysis"]["mentioned"] for x in rs_all)
            tag = f'<span class="tag on">named in {hits} of {len(rs_all)}</span>' if hits else \
                f'<span class="tag">not named</span>'
            out.append(f"<details><summary><span>{_e(qtext[qid])}</span>{tag}</summary><div class=\"answers\">")
            for x in rs_all:
                rep = f" (ask {x['repeat']})" if len(by_q[qid].get(x['provider'], [])) > 1 else ""
                src = _sources(x.get("cited_urls", []))
                out.append(
                    f'<div class="answer"><h4>{_e(_label(x["provider"]))}{_e(rep)}</h4>'
                    f'<div class="text">{_highlight(x.get("answer", ""), names, domains)}</div>'
                    f'<div class="src">Sources: {src}</div></div>'
                )
            out.append("</div></details>")

    # Competing sources
    if disc:
        out.append("<h2>Who shows up instead</h2>")
        out.append('<p class="lede">The websites each assistant cited most often. These are the pages AI trusts '
                   "for your topics.</p>")
        out.append('<div class="cards">')
        for p in providers:
            doms = count_domains([r.get("cited_urls", []) for r in disc if r["provider"] == p]).most_common(10)
            items = "".join(
                f'<li><span class="{"us" if dom in domains else ""}">{_e(dom)}</span> &middot; {c}</li>' for dom, c in doms
            ) or "<li>No sources recorded</li>"
            out.append(f'<div class="card"><h3>{_e(_label(p))}</h3><ul class="domains">{items}</ul></div>')
        out.append("</div>")

    # Branded checks
    if branded:
        out.append("<h2>What AI says about you</h2>")
        out.append('<p class="lede">These questions name you directly, so they are not in the numbers above. '
                   "Read them for accuracy: a confident wrong answer about your prices or services matters more "
                   "than a missing one.</p>")
        for x in branded:
            out.append(
                f'<details><summary><span>{_e(_label(x["provider"]))}: {_e(x["question"])}</span>'
                f'<span class="tag">review</span></summary><div class="answers"><div class="answer">'
                f'<div class="text">{_highlight(x.get("answer", ""), names, domains)}</div>'
                f'<div class="src">Sources: {_sources(x.get("cited_urls", []))}</div>'
                "</div></div></details>"
            )

    out.append(
        '<h2>How to read this</h2><div class="howto"><ul>'
        "<li>AI answers change from day to day. Trust the range, not one percentage.</li>"
        "<li>Compare month to month with the same questions. A change only counts when the ranges stop overlapping.</li>"
        "<li>Answers were collected in fresh sessions. People signed in to these apps can see different, personalized answers.</li>"
        "<li>&quot;Named&quot; is not the same as &quot;recommended well&quot;. Read the answers to see how you are described.</li>"
        "</ul></div>"
    )
    out.append(f'<footer>Generated {datetime.now().strftime("%Y-%m-%d %H:%M")} by the AI Visibility Checker.</footer>')
    out.append("</main></body></html>")
    return "\n".join(out)
