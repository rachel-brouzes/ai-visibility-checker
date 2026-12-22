"""Providers: each one asks a question and returns a normalised Answer.

Only the standard library is used for HTTP, so there is nothing to install
beyond PyYAML. The parse_* functions are pure so they can be tested against
saved example responses without any network or API keys.

Request and response shapes were checked against each vendor's docs on
2026-12-14. Vendors change these, so if a provider starts failing, compare
against the current docs first.
"""

from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


@dataclass
class Answer:
    text: str = ""
    cited_urls: list[str] = field(default_factory=list)      # sources the answer cites
    retrieved_urls: list[str] = field(default_factory=list)  # everything search returned
    searches: list[str] = field(default_factory=list)        # queries the model ran
    error: str | None = None


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for i in items:
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    return out


# ---------------------------------------------------------------- HTTP helper

_RETRY_STATUS = {429, 500, 502, 503, 529}


def post_json(url: str, headers: dict, body: dict, timeout: int = 180, tries: int = 4) -> dict:
    data = json.dumps(body).encode("utf-8")
    last = ""
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            last = f"HTTP {e.code}: {detail}"
            if e.code not in _RETRY_STATUS:
                break
        except (urllib.error.URLError, TimeoutError) as e:
            last = f"network error: {e}"
        time.sleep(min(2 ** attempt * 2, 30) + random.random())
    raise RuntimeError(last)


# ------------------------------------------------------------------ Anthropic

def parse_anthropic(resp: dict) -> Answer:
    """Messages API response with the web_search server tool."""
    text_parts: list[str] = []
    cited: list[str] = []
    retrieved: list[str] = []
    searches: list[str] = []
    for block in resp.get("content", []):
        t = block.get("type")
        if t == "text":
            text_parts.append(block.get("text", ""))
            for c in block.get("citations") or []:
                if c.get("type") == "web_search_result_location":
                    cited.append(c.get("url", ""))
        elif t == "server_tool_use" and block.get("name") == "web_search":
            q = (block.get("input") or {}).get("query")
            if q:
                searches.append(q)
        elif t == "web_search_tool_result":
            content = block.get("content")
            if isinstance(content, list):  # on error this is a single object instead
                for r in content:
                    if r.get("type") == "web_search_result":
                        retrieved.append(r.get("url", ""))
    return Answer(
        text="".join(text_parts).strip(),
        cited_urls=_dedupe(cited),
        retrieved_urls=_dedupe(retrieved + cited),
        searches=searches,
    )


class AnthropicProvider:
    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self, model: str, max_searches: int = 3, api_key: str | None = None):
        self.model = model
        self.max_searches = max_searches
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")

    def ask(self, question: str) -> Answer:
        messages = [{"role": "user", "content": question}]
        tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": self.max_searches}]
        merged = Answer()
        # Server tools can pause a long turn. Continue up to 3 times.
        for _ in range(4):
            resp = post_json(
                self.url,
                {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
                {"model": self.model, "max_tokens": 2000, "messages": messages, "tools": tools},
            )
            part = parse_anthropic(resp)
            merged.text += part.text
            merged.cited_urls = _dedupe(merged.cited_urls + part.cited_urls)
            merged.retrieved_urls = _dedupe(merged.retrieved_urls + part.retrieved_urls)
            merged.searches += part.searches
            if resp.get("stop_reason") != "pause_turn":
                break
            messages = messages + [{"role": "assistant", "content": resp.get("content", [])}]
        return merged


# --------------------------------------------------------------------- OpenAI

def parse_openai(resp: dict) -> Answer:
    """Responses API response with the web_search tool."""
    text_parts: list[str] = []
    cited: list[str] = []
    searches: list[str] = []
    for item in resp.get("output", []):
        t = item.get("type")
        if t == "web_search_call":
            action = item.get("action") or {}
            qs = action.get("queries") or ([action["query"]] if action.get("query") else [])
            searches += [q for q in qs if q]
        elif t == "message":
            for c in item.get("content", []):
                if c.get("type") == "output_text":
                    text_parts.append(c.get("text", ""))
                    for a in c.get("annotations") or []:
                        if a.get("type") == "url_citation":
                            cited.append(a.get("url", ""))
    cited = _dedupe(cited)
    # The Responses API does not return the full result list by default, so
    # "retrieved" can only be as good as "cited" here.
    return Answer(text="".join(text_parts).strip(), cited_urls=cited, retrieved_urls=list(cited), searches=searches)


class OpenAIProvider:
    name = "openai"
    url = "https://api.openai.com/v1/responses"

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")

    def ask(self, question: str) -> Answer:
        resp = post_json(
            self.url,
            {"Authorization": f"Bearer {self.api_key}"},
            {"model": self.model, "tools": [{"type": "web_search"}], "input": question},
        )
        return parse_openai(resp)


# ----------------------------------------------------------------------- Mock

class MockProvider:
    """Fake answers for testing the pipeline. NEVER treat its numbers as real."""

    name = "mock"
    model = "mock-1"

    _OTHERS = ["squarespace.com", "wix.com", "mindbodyonline.com", "clutch.co", "yogajournal.com", "reddit.com"]

    def __init__(self, seed: int = 7, brand_rate: float = 0.25):
        self.rng = random.Random(seed)
        self.brand_rate = brand_rate

    def ask(self, question: str) -> Answer:
        include = self.rng.random() < self.brand_rate and "Fourth House" not in question
        lines = ["Here are some options:", ""]
        names = ["Squarespace", "Wix", "Mindbody", "A local freelance developer"]
        self.rng.shuffle(names)
        if include:
            names.insert(self.rng.randint(0, 2), "Fourth House Development")
        for i, n in enumerate(names, start=1):
            lines.append(f"{i}. **{n}**: a possible fit for this need.")
        if "Fourth House" in question:
            lines = ["Fourth House Development is a web studio for wellness businesses."]
        urls = self.rng.sample(self._OTHERS, 3)
        cited = [f"https://www.{d}/" for d in urls]
        if include and self.rng.random() < 0.6:
            cited.append("https://www.fourthhousedevelopment.com/")
        return Answer(text="\n".join(lines), cited_urls=cited, retrieved_urls=cited, searches=[question])


def build_providers(cfg: dict, names: list[str]) -> list:
    pcfg = cfg.get("providers", {})
    out = []
    for n in names:
        if n == "anthropic":
            out.append(AnthropicProvider(pcfg["anthropic"]["model"], pcfg["anthropic"].get("max_searches", 3)))
        elif n == "openai":
            out.append(OpenAIProvider(pcfg["openai"]["model"]))
        elif n == "mock":
            out.append(MockProvider())
        else:
            raise ValueError(f"unknown provider: {n}")
    return out
