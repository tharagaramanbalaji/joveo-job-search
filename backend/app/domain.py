"""Small domain lookups shared by nodes (no I/O)."""

from __future__ import annotations

# Countries served by the Adzuna jobs API, with their local currency.
# Verified against a live call in Phase 3; India ('in') is the primary market.
ADZUNA_COUNTRY_CURRENCY: dict[str, str] = {
    "in": "INR",
    "us": "USD",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "nz": "NZD",
    "sg": "SGD",
    "za": "ZAR",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "it": "EUR",
    "es": "EUR",
    "at": "EUR",
    "be": "EUR",
    "pl": "PLN",
    "ch": "CHF",
    "br": "BRL",
    "mx": "MXN",
}


def currency_for_country(country_code: str | None, default: str) -> str:
    if not country_code:
        return default
    return ADZUNA_COUNTRY_CURRENCY.get(country_code.lower(), default)


def is_supported_country(country_code: str | None) -> bool:
    return bool(country_code) and country_code.lower() in ADZUNA_COUNTRY_CURRENCY
