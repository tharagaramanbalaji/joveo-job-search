"""Live smoke test for one jobs provider: exactly ONE real API call (cached afterwards).

Usage (from backend/):
    .venv\\Scripts\\python -m scripts.check_jobs --provider adzuna
    .venv\\Scripts\\python -m scripts.check_jobs --provider jooble
Reports the real response shape: counts, fields, salary disclosure, location labels, and how many
records pass our city filter. Never prints credentials. A repeat run within the cache TTL replays
the saved response and costs nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from app.config import get_settings
from app.logging_setup import configure_logging
from app.processing.locations import matches_location
from app.tools.adzuna import AdzunaClient
from app.tools.jobs_base import JobsApiError
from app.tools.jooble import JoobleClient
from app.tools.sources import CachedSource, CallBudget


def location_of(record: dict, provider: str) -> tuple[str | None, list[str] | None]:
    if provider == "jooble":
        loc = record.get("location")
        return loc, [p.strip() for p in (loc or "").split(",")]
    loc = record.get("location") or {}
    return loc.get("display_name"), loc.get("area")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["adzuna", "jooble"], default="adzuna")
    parser.add_argument("--what", default="data analyst")
    parser.add_argument("--where", default="Bangalore")
    parser.add_argument("--country", default="in")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging("WARNING")
    budget = CallBudget(settings.jobs_cache_dir / "usage.json", {"adzuna": settings.adzuna_call_budget})
    client = AdzunaClient(settings, budget=budget) if args.provider == "adzuna" else JoobleClient(settings)
    if not client.configured():
        print(f"{args.provider} credentials are missing from the repo-root .env.")
        return 1
    source = CachedSource(client, settings.jobs_cache_dir / "responses", settings.jobs_cache_ttl_hours)

    try:
        page = source.search(country=args.country, what=args.what, where=args.where, page=1, max_days_old=30)
    except JobsApiError as exc:
        print(f"FAILED ({exc.kind}): {exc}")
        return 1

    if args.provider == "adzuna":
        remaining = budget.remaining("adzuna")
        print(f"Adzuna calls used: {budget.used('adzuna')}" + (f", remaining budget: {remaining}" if remaining is not None else ""))
    results = page.results
    print(f"[{args.provider}] '{args.what}' in {args.where}: total available={page.count}, "
          f"returned={len(results)}, cached={page.cached}")
    if not results:
        return 0
    print("fields present:", dict(Counter(k for r in results for k in r).most_common()))
    if args.provider == "adzuna":
        with_salary = [r for r in results if r.get("salary_min") or r.get("salary_max")]
        predicted = sum(str(r.get("salary_is_predicted")) == "1" for r in with_salary)
        print(f"salary present={len(with_salary)}/{len(results)}, predicted={predicted}")
        if with_salary:
            r = with_salary[0]
            print(f"salary sample: min={r.get('salary_min')} max={r.get('salary_max')} predicted={r.get('salary_is_predicted')}")
    else:
        texts = [r.get("salary") for r in results if r.get("salary")]
        print(f"salary text present={len(texts)}/{len(results)}; samples: {texts[:3]}")
    labels = Counter(location_of(r, args.provider)[0] for r in results)
    print("location labels:", dict(labels.most_common(6)))
    inside = sum(matches_location(args.where, *location_of(r, args.provider)) for r in results)
    print(f"pass our city filter for '{args.where}': {inside}/{len(results)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
