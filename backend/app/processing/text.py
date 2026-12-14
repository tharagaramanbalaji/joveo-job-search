"""Deterministic text normalization for titles, companies and descriptions."""

from __future__ import annotations

import html
import re

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_NON_WORD = re.compile(r"[^a-z0-9+#/& ]+")
_COMPANY_SUFFIXES = re.compile(
    r"\b(private limited|pvt\.? ltd\.?|pvt|ltd\.?|limited|llp|llc|inc\.?|incorporated|corp\.?|corporation|co\.?|gmbh|plc)\s*$"
)


def clean_text(value: str | None) -> str:
    """Strip HTML tags/entities and collapse whitespace. Adzuna descriptions are HTML snippets."""
    if not value:
        return ""
    text = html.unescape(_TAG.sub(" ", value)).replace("\ufffd", " ")  # drop undecodable chars seen in live data
    return _SPACE.sub(" ", text).strip()


def normalize_title(title: str) -> str:
    """'Sr. Data Analyst (SQL) - Bangalore' -> 'sr data analyst bangalore'. Used for matching/dedupe only;
    the original title is always kept for display."""
    t = _BRACKETS.sub(" ", clean_text(title).lower())
    t = t.replace(" - ", " ").replace("–", " ")
    t = _NON_WORD.sub(" ", t)
    return _SPACE.sub(" ", t).strip()


def normalize_company(name: str | None) -> str | None:
    if not name:
        return None
    c = _NON_WORD.sub(" ", clean_text(name).lower())
    c = _SPACE.sub(" ", c).strip()
    previous = None
    while previous != c:  # strip stacked suffixes: "x technologies pvt ltd"
        previous = c
        c = _COMPANY_SUFFIXES.sub("", c).strip()
    return c or None
