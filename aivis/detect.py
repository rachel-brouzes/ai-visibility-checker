"""Decide whether an AI answer mentions or cites a brand.

This is the measuring instrument of the whole project, so it is kept small,
pure (no network) and covered by labelled test cases in tests/test_detect.py.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, asdict
from urllib.parse import urlparse

# Two-part public suffixes we are likely to meet. Not a full public suffix list.
_MULTI_TLDS = {"co.uk", "org.uk", "com.au", "co.nz", "co.in", "com.br"}

_LIST_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+(.*)$")


def domain_of(url: str) -> str:
    """Registrable domain of a URL: https://www.blog.Example.com/x -> example.com"""
    if not url:
        return ""
    host = (urlparse(url if "//" in url else "//" + url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    labels = [p for p in host.split(".") if p]
    if len(labels) >= 3 and ".".join(labels[-2:]) in _MULTI_TLDS:
        return ".".join(labels[-3:])
    if len(labels) >= 2:
        return ".".join(labels[-2:])
    return host


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _name_pattern(name: str) -> re.Pattern:
    # Whole-phrase match, case-insensitive, tolerant of extra whitespace.
    parts = [re.escape(p) for p in _norm(name).split(" ")]
    return re.compile(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)", re.IGNORECASE)


@dataclass
class Entity:
    names: list[str]
    domains: list[str]

    @classmethod
    def from_config(cls, cfg: dict | None) -> "Entity":
        cfg = cfg or {}
        return cls(names=list(cfg.get("names", [])), domains=[d.lower() for d in cfg.get("domains", [])])


def _list_items(text: str) -> list[str]:
    """Split an answer into list items (numbered or bulleted), including their
    continuation lines. Used to work out where in a recommendation list a
    brand appears."""
    items: list[str] = []
    current: list[str] | None = None
    for line in (text or "").splitlines():
        m = _LIST_ITEM.match(line)
        if m:
            if current is not None:
                items.append(" ".join(current))
            current = [m.group(1)]
        elif current is not None:
            if line.strip():
                current.append(line.strip())
            else:
                items.append(" ".join(current))
                current = None
    if current is not None:
        items.append(" ".join(current))
    return items


@dataclass
class Analysis:
    mentioned: bool          # brand name or domain appears in the answer text
    cited: bool              # a source the answer actually cites is on the brand domain
    retrieved: bool          # brand domain appeared in the search results at all
    list_rank: int | None    # 1-based position in a list of recommendations, if any
    list_size: int           # number of list items in the answer
    related_mentioned: bool  # the sister business appeared (tracked separately)
    cited_domains: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def analyze(
    text: str,
    cited_urls: list[str],
    retrieved_urls: list[str],
    brand: Entity,
    related: Entity | None = None,
) -> Analysis:
    text = text or ""
    name_hit = any(_name_pattern(n).search(text) for n in brand.names)
    domain_text_hit = any(
        re.search(r"(?<![\w.-])(?:www\.)?" + re.escape(d) + r"(?![\w-]|\.\w)", text, re.IGNORECASE)
        for d in brand.domains
    )
    mentioned = name_hit or domain_text_hit

    brand_domains = set(brand.domains)
    cited_domains = [domain_of(u) for u in cited_urls]
    cited = any(d in brand_domains for d in cited_domains)
    retrieved = any(domain_of(u) in brand_domains for u in retrieved_urls) or cited

    items = _list_items(text)
    rank = None
    if mentioned:
        for i, item in enumerate(items, start=1):
            if any(_name_pattern(n).search(item) for n in brand.names) or any(
                d in item.lower() for d in brand.domains
            ):
                rank = i
                break

    related_hit = False
    if related:
        related_hit = any(_name_pattern(n).search(text) for n in related.names) or any(
            d in text.lower() for d in related.domains
        )

    return Analysis(
        mentioned=mentioned,
        cited=cited,
        retrieved=retrieved,
        list_rank=rank,
        list_size=len(items),
        related_mentioned=related_hit,
        cited_domains=cited_domains,
    )


def count_domains(url_lists: list[list[str]], exclude: set[str] | None = None) -> Counter:
    """How many answers cited each domain (each domain counted once per answer)."""
    exclude = exclude or set()
    c: Counter = Counter()
    for urls in url_lists:
        for d in {domain_of(u) for u in urls}:
            if d and d not in exclude:
                c[d] += 1
    return c
