"""Parsers tested against hand-built responses that follow the documented
shapes (checked 2026-12-14). They are NOT recordings of real API calls."""

from aivis.providers import parse_anthropic, parse_openai

ANTHROPIC_RESP = {
    "stop_reason": "end_turn",
    "content": [
        {"type": "text", "text": "Let me search."},
        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "yoga studio web designers"}},
        {
            "type": "web_search_tool_result",
            "tool_use_id": "s1",
            "content": [
                {"type": "web_search_result", "url": "https://a.com/x", "title": "A", "page_age": "May 1, 2026"},
                {"type": "web_search_result", "url": "https://www.fourthhousedevelopment.com/", "title": "4HD"},
            ],
        },
        {
            "type": "text",
            "text": "Fourth House Development is one option.",
            "citations": [
                {"type": "web_search_result_location", "url": "https://www.fourthhousedevelopment.com/", "title": "4HD", "cited_text": "..."}
            ],
        },
    ],
}

ANTHROPIC_ERR = {
    "content": [
        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "q"}},
        {"type": "web_search_tool_result", "tool_use_id": "s1", "content": {"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"}},
        {"type": "text", "text": "I could not search."},
    ]
}

OPENAI_RESP = {
    "output": [
        {"type": "web_search_call", "id": "w1", "status": "completed", "action": {"type": "search", "query": "yoga web design"}},
        {
            "type": "message",
            "role": "assistant",
            "content": [
                {
                    "type": "output_text",
                    "text": "1. Wix\n2. Fourth House Development",
                    "annotations": [
                        {"type": "url_citation", "start_index": 0, "end_index": 5, "url": "https://wix.com/", "title": "Wix"},
                        {"type": "url_citation", "start_index": 6, "end_index": 9, "url": "https://wix.com/", "title": "Wix"},
                    ],
                }
            ],
        },
    ]
}


def test_anthropic_parse():
    a = parse_anthropic(ANTHROPIC_RESP)
    assert a.text.startswith("Let me search.")
    assert a.cited_urls == ["https://www.fourthhousedevelopment.com/"]
    assert "https://a.com/x" in a.retrieved_urls
    assert a.searches == ["yoga studio web designers"]


def test_anthropic_error_block_does_not_crash():
    a = parse_anthropic(ANTHROPIC_ERR)
    assert a.text == "I could not search." and a.retrieved_urls == []


def test_openai_parse_dedupes():
    a = parse_openai(OPENAI_RESP)
    assert a.cited_urls == ["https://wix.com/"]
    assert a.searches == ["yoga web design"]
    assert "Fourth House Development" in a.text
