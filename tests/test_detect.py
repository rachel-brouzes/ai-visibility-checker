"""The 'eval of the eval': labelled examples that prove the detector measures
what we think it measures. If you change detect.py, these must still pass."""

import pytest

from aivis.detect import Entity, analyze, domain_of

BRAND = Entity(names=["Fourth House Development", "Rachel Brouzes"], domains=["fourthhousedevelopment.com"])
RELATED = Entity(names=["Fourth House Yoga"], domains=["fourthhouseyoga.com"])


def a(text, cited=(), retrieved=()):
    return analyze(text, list(cited), list(retrieved), BRAND, RELATED)


# (text, expected_mentioned)
MENTION_CASES = [
    ("Try Fourth House Development for custom sites.", True),
    ("try fourth house development", True),
    ("Fourth  House\nDevelopment is a studio", True),
    ("Rachel Brouzes builds sites for yoga teachers.", True),
    ("See fourthhousedevelopment.com for details.", True),
    ("See https://www.fourthhousedevelopment.com/ai-agents", True),
    ("Go to fourthhousedevelopment.com.", True),  # full stop at the end of a sentence
    # Must NOT count:
    ("Fourth House Yoga offers classes.", False),
    ("A house development company in the fourth district.", False),
    ("Visit fourthhouseyoga.com", False),
    ("notfourthhousedevelopment.com is unrelated", False),
    ("Try fourthhousedevelopment.com.evil.net", False),  # look-alike that starts with our domain
    ("Squarespace and Wix are popular.", False),
    ("", False),
]


@pytest.mark.parametrize("text,expected", MENTION_CASES)
def test_mention(text, expected):
    assert a(text).mentioned is expected


def test_related_tracked_separately():
    r = a("Fourth House Yoga offers classes.")
    assert r.related_mentioned is True and r.mentioned is False


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.fourthhousedevelopment.com/resume", "fourthhousedevelopment.com"),
        ("http://Blog.Example.COM/x?y=1", "example.com"),
        ("https://shop.example.co.uk/a", "example.co.uk"),
        ("fourthhousedevelopment.com/x", "fourthhousedevelopment.com"),
        ("", ""),
    ],
)
def test_domain_of(url, expected):
    assert domain_of(url) == expected


def test_citation_and_retrieval():
    r = a("x", cited=["https://www.fourthhousedevelopment.com/"], retrieved=[])
    assert r.cited and r.retrieved


def test_retrieved_but_not_cited():
    r = a("x", cited=["https://wix.com"], retrieved=["https://fourthhousedevelopment.com/a", "https://wix.com"])
    assert r.retrieved and not r.cited


def test_lookalike_domain_not_cited():
    r = a("x", cited=["https://fourthhousedevelopment.com.evil.io/"])
    assert not r.cited


def test_list_rank():
    text = "Options:\n1. Squarespace\n2. **Fourth House Development**: custom\n3. Wix"
    r = a(text)
    assert r.list_rank == 2 and r.list_size == 3


def test_list_rank_bullets_and_continuation():
    text = "- Wix\n- Squarespace\n- Mindbody\n  also see\n  Fourth House Development for custom work\n\nDone."
    r = a(text)
    assert r.list_rank == 3


def test_no_rank_when_not_in_list():
    r = a("Fourth House Development is great.\n1. Wix\n2. Squarespace")
    assert r.mentioned and r.list_rank is None
