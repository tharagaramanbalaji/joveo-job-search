"""Salary normalization and statistics. Deterministic; no LLM involved.

Rules (decision D39):
* Employer-disclosed and API-predicted salaries are analysed separately and never mixed.
* Everything is normalized to the plan currency per YEAR. Other currencies are excluded, not
  converted (no exchange-rate guesswork).
* Monthly figures are annualized x12. Hourly/daily/weekly figures are EXCLUDED: converting them
  needs working-hours assumptions we cannot justify from a posting.
* When the source gives numbers with no period (Adzuna), the period is inferred from magnitude
  per currency; implausible magnitudes are excluded with a note.
* Postings with no salary are excluded from the statistics but counted in disclosure coverage.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

from app.schemas import Posting, SalaryInfo, SalaryPeriod, SalaryStats

# Plausible ANNUAL ranges per currency, and the band treated as monthly when no period is given.
ANNUAL_RANGE = {
    "INR": (120_000, 60_000_000),
    "USD": (15_000, 1_500_000),
    "GBP": (12_000, 1_000_000),
    "EUR": (12_000, 1_000_000),
    "CAD": (15_000, 1_500_000),
    "AUD": (20_000, 1_500_000),
    "SGD": (15_000, 1_500_000),
}
MONTHLY_RANGE = {
    "INR": (10_000, 120_000),
    "USD": (1_000, 15_000),
    "GBP": (800, 12_000),
    "EUR": (800, 12_000),
}

_SYMBOLS = {"₹": "INR", "rs": "INR", "inr": "INR", "$": "USD", "usd": "USD", "£": "GBP", "gbp": "GBP", "€": "EUR", "eur": "EUR"}
_PERIOD_WORDS = [
    (re.compile(r"\b(per\s+hour|an?\s+hour|hourly|/\s*hr|/\s*hour|p\.?h\.?)\b", re.I), SalaryPeriod.HOUR),
    (re.compile(r"\b(per\s+day|a\s+day|daily|/\s*day)\b", re.I), SalaryPeriod.DAY),
    (re.compile(r"\b(per\s+week|a\s+week|weekly|/\s*week)\b", re.I), None),  # weekly: excluded like hourly
    (re.compile(r"\b(per\s+month|a\s+month|monthly|/\s*month|/\s*mo|p\.?m\.?)\b", re.I), SalaryPeriod.MONTH),
    (re.compile(r"\b(per\s+annum|per\s+year|a\s+year|yearly|annual(ly)?|/\s*yr|/\s*year|p\.?a\.?|lpa|ctc)\b", re.I), SalaryPeriod.YEAR),
]
_NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|lpa|cr|crore|crores)?\b", re.I)
_MULT = {"k": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "l": 1e5, "lac": 1e5, "lakh": 1e5, "lakhs": 1e5, "lpa": 1e5,
         "cr": 1e7, "crore": 1e7, "crores": 1e7}


@dataclass
class ParsedSalary:
    low: float | None
    high: float | None
    currency: str | None
    period: SalaryPeriod | None  # None = an excluded period (weekly)
    period_stated: bool


def parse_salary_text(text: str) -> ParsedSalary | None:
    """Parse free text like '$153.2k - $269.2k', '₹6,00,000 - ₹9,00,000 a year', '10-15 LPA',
    '$25 - $30 an hour'. Returns None when no amount is found."""
    if not text:
        return None
    lowered = text.lower()
    currency = None
    for symbol, code in _SYMBOLS.items():
        if (symbol.isalpha() and re.search(rf"\b{symbol}\b", lowered)) or (not symbol.isalpha() and symbol in text):
            currency = code
            break
    period, stated = SalaryPeriod.UNKNOWN, False
    for pattern, p in _PERIOD_WORDS:
        if pattern.search(text):
            period, stated = p, True
            break
    if re.search(r"\b(lpa|lakh|lakhs|lac|crore|cr)\b", lowered):
        currency = currency or "INR"
    values = []
    for amount, suffix in _NUMBER.findall(text):
        try:
            v = float(amount.replace(",", ""))
        except ValueError:
            continue
        if suffix:
            v *= _MULT[suffix.lower()]
        values.append(v)
    # "10-15 LPA": the unit appears once after the range; apply it to the bare first number.
    unit = re.search(r"\d\s*(k|lpa|lakh|lakhs|lac|l|cr|crore)\b", lowered)
    if unit and len(values) >= 2 and values[0] < values[1] / 50:
        values[0] *= _MULT[unit.group(1)]
    values = [v for v in values if v > 0]
    if not values:
        return None
    return ParsedSalary(min(values), max(values), currency, period, stated)


def infer_period(value: float, currency: str) -> SalaryPeriod:
    """Infer the period of a bare number from its magnitude (used when the source states none)."""
    lo, hi = ANNUAL_RANGE.get(currency, (10_000, 10_000_000))
    if lo <= value <= hi:
        return SalaryPeriod.YEAR
    mlo, mhi = MONTHLY_RANGE.get(currency, (0, 0))
    if mlo <= value < mhi:
        return SalaryPeriod.MONTH
    return SalaryPeriod.UNKNOWN


def normalize_salary(salary: SalaryInfo, target_currency: str) -> SalaryInfo:
    """Fill period / annual_* / usable / note on a copy of ``salary``."""
    s = salary.model_copy()
    low, high, currency, period = s.raw_min, s.raw_max, s.currency, s.period

    if s.raw_text and low is None and high is None:
        parsed = parse_salary_text(s.raw_text)
        if parsed is None:
            return s.model_copy(update={"usable": False, "note": f"No amount found in '{s.raw_text}'"})
        low, high = parsed.low, parsed.high
        currency = parsed.currency or currency
        if parsed.period is None:
            return s.model_copy(update={"usable": False, "note": "Weekly pay excluded (no defensible annual conversion)"})
        period = parsed.period

    if low is None and high is None:
        return s.model_copy(update={"usable": False, "note": "No salary given"})
    low, high = low or high, high or low
    if low > high:
        low, high = high, low
    if currency and currency != target_currency:
        return s.model_copy(update={"usable": False, "currency": currency,
                                    "note": f"Salary in {currency}, not {target_currency}; not converted"})
    currency = currency or target_currency

    if period == SalaryPeriod.UNKNOWN:
        period = infer_period((low + high) / 2, currency)
        if period == SalaryPeriod.UNKNOWN:
            return s.model_copy(update={"usable": False, "note": f"Amount {low:,.0f}-{high:,.0f} {currency} has no plausible period"})
        inferred = True
    else:
        inferred = False

    if period in (SalaryPeriod.HOUR, SalaryPeriod.DAY):
        return s.model_copy(update={"usable": False, "period": period,
                                    "note": f"{'Hourly' if period == SalaryPeriod.HOUR else 'Daily'} rate excluded (no defensible annual conversion)"})
    factor = 12 if period == SalaryPeriod.MONTH else 1
    annual_low, annual_high = low * factor, high * factor
    lo, hi = ANNUAL_RANGE.get(currency, (1, float("inf")))
    if not (lo <= (annual_low + annual_high) / 2 <= hi):
        return s.model_copy(update={"usable": False, "note": f"Annualized {annual_low:,.0f}-{annual_high:,.0f} {currency} is implausible"})
    note = None
    if period == SalaryPeriod.MONTH:
        note = "Monthly figure x12" + (" (period inferred from amount)" if inferred else "")
    elif inferred:
        note = "Period inferred as yearly from amount"
    return s.model_copy(update={
        "currency": currency, "period": period, "annual_min": annual_low, "annual_max": annual_high,
        "annual_mid": (annual_low + annual_high) / 2, "usable": True, "note": note,
    })


def salary_stats(postings: list[Posting]) -> SalaryStats:
    """Median and interquartile range of annual mid-points (inclusive quartiles)."""
    pairs = sorted((p.salary.annual_mid, p.posting_id) for p in postings if p.salary.usable and p.salary.annual_mid)
    values = [v for v, _ in pairs]
    if not values:
        return SalaryStats(count=0)
    if len(values) == 1:
        p25 = median = p75 = values[0]
    else:
        p25, median, p75 = statistics.quantiles(values, n=4, method="inclusive")
    return SalaryStats(
        count=len(values), median=round(median), p25=round(p25), p75=round(p75),
        min=round(values[0]), max=round(values[-1]), posting_ids=[pid for _, pid in pairs],
    )
