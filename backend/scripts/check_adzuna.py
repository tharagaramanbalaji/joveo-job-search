"""Live smoke test for the Adzuna integration (3 API calls). Never prints credentials.

Usage (from backend/):  .venv\\Scripts\\python -m scripts.check_adzuna
Confirms India support and reports what the real data looks like: counts, fields, salary
disclosure vs. prediction, and how locations are labelled (Bangalore vs. Bengaluru).
"""

from __future__ import annotations

import sys
from collections import Counter

from app.config import get_settings
from app.logging_setup import configure_logging
from app.processing.locations import matches_location
from app.tools.adzuna import AdzunaClient, AdzunaError


def main() -> int:
    settings = get_settings()
    configure_logging("WARNING")
    if [m for m in settings.missing_credentials() if "ADZUNA" in m]:
        print("Missing ADZUNA_APP_ID / ADZUNA_APP_KEY in the repo-root .env.")
        return 1
    client = AdzunaClient(settings)

    for where in ("Bangalore", "Bengaluru"):
        try:
            page = client.search(country="in", what="data analyst", where=where, max_days_old=30)
        except AdzunaError as exc:
            print(f"[{where}] FAILED ({exc.kind}): {exc}")
            return 1
        results = page.results
        print(f"\n[{where}] total available={page.count}, returned on page 1={len(results)}")
        if not results:
            continue
        fields = Counter(k for r in results for k in r)
        print("  fields present (count of records):", dict(fields.most_common()))
        with_salary = [r for r in results if r.get("salary_min") or r.get("salary_max")]
        predicted = [r for r in with_salary if str(r.get("salary_is_predicted")) == "1"]
        print(f"  salary present={len(with_salary)}, of which predicted={len(predicted)}")
        if with_salary:
            sample = with_salary[0]
            print(f"  salary sample: min={sample.get('salary_min')} max={sample.get('salary_max')} predicted={sample.get('salary_is_predicted')}")
        labels = Counter((r.get("location") or {}).get("display_name") for r in results)
        print("  location labels:", dict(labels.most_common(6)))
        inside = sum(matches_location("Bangalore", (r.get("location") or {}).get("display_name"), (r.get("location") or {}).get("area")) for r in results)
        print(f"  pass our Bangalore city filter: {inside}/{len(results)}")
        desc_len = sorted(len(r.get("description") or "") for r in results)
        print(f"  description length: median={desc_len[len(desc_len) // 2]} max={desc_len[-1]} chars (snippet only)")

    try:
        page2 = client.search(country="in", what="data analyst", where="Bangalore", page=2, max_days_old=30)
        print(f"\n[page 2] returned={len(page2.results)}")
    except AdzunaError as exc:
        print(f"\n[page 2] FAILED ({exc.kind}): {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
