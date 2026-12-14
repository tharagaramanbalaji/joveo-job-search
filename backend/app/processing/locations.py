"""City constraint: decide whether a posting is inside the requested location.

Adzuna returns ``location.display_name`` (e.g. "Bangalore, Karnataka") and ``location.area``
(e.g. ["India", "Karnataka", "Bangalore"]). We never broaden beyond the requested city, so a
posting counts only if one of those fields names the city (or one of its known aliases).
"""

from __future__ import annotations

import re

# Official/colloquial names that refer to the same city. Extend as needed.
CITY_ALIASES: list[set[str]] = [
    {"bangalore", "bengaluru", "bangalore urban", "bengaluru urban"},
    {"mumbai", "bombay", "navi mumbai"},
    {"gurgaon", "gurugram"},
    {"delhi", "new delhi", "delhi ncr"},
    {"chennai", "madras"},
    {"kolkata", "calcutta"},
    {"pune", "poona"},
    {"hyderabad", "secunderabad"},
    {"thiruvananthapuram", "trivandrum"},
    {"kochi", "cochin"},
    {"mysore", "mysuru"},
    {"new york", "new york city", "nyc", "manhattan"},
]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", text.lower())).strip()


def city_names(city: str) -> set[str]:
    key = _norm(city)
    for group in CITY_ALIASES:
        if key in group:
            return set(group)
    return {key}


def matches_location(target: str, display_name: str | None, area: list[str] | None) -> bool:
    """True if the posting's location fields name ``target`` (city or region) or an alias.

    Matching is on whole words so that 'Delhi' does not match 'New Delhi Road, Pune' by accident
    only through substrings of other words.
    """
    names = city_names(target)
    fields = [_norm(a) for a in (area or [])]
    if display_name:
        fields.extend(_norm(part) for part in display_name.split(","))
        fields.append(_norm(display_name))
    for field in fields:
        padded = f" {field} "
        if any(f" {name} " in padded for name in names):
            return True
    return False
