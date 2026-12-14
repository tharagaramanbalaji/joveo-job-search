"""Jooble backup source, Adzuna call budget, response cache and provider fallback.

All HTTP is ``httpx.MockTransport``; Jooble records are SYNTHETIC, shaped after Jooble's sample code.
"""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from app.config import Settings
from app.logging_setup import redact
from app.processing.postings import normalize_record, process_batch
from app.schemas import SearchPlan
from app.tools.adzuna import AdzunaClient
from app.tools.jobs_base import JobsApiError, JobsPage
from app.tools.jooble import JoobleClient
from app.tools.sources import CachedSource, CallBudget, FallbackSource, build_jobs_source
from tests.conftest import MockAdzuna, adzuna_record

PLAN = SearchPlan(role="Data Analyst", title_variants=["Data Analyst"], city="Bangalore", country_code="in")


def jooble_job(i: int, **over) -> dict:
    job = {
        "id": 5000 + i,
        "title": "<b>Data</b> Analyst",
        "location": "Bengaluru, Karnataka",
        "snippet": "&nbsp;Looking for a <b>data analyst</b> with SQL...",
        "salary": "₹6,00,000 - ₹9,00,000 a year",
        "source": "naukri.com",
        "type": "Full-time",
        "link": f"https://jooble.org/desc/{5000 + i}",
        "company": f"Jooble Employer {i}",
        "updated": "2026-12-10T00:00:00.0000000",
    }
    job.update(over)
    return job


def jooble_client(settings, handler):
    return JoobleClient(settings, http=httpx.Client(transport=httpx.MockTransport(handler)), backoff_base=0, today=date(2026, 12, 14))


@pytest.fixture
def jooble_settings(tmp_path) -> Settings:
    return Settings(_env_file=None, jooble_api_key="jbl-secret", jobs_cache_dir=tmp_path)


# ---------- Jooble client ----------

def test_jooble_posts_expected_body_and_parses(jooble_settings):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"totalCount": 321, "jobs": [jooble_job(1), "garbage"]})

    page = jooble_client(jooble_settings, handler).search(country="in", what="data analyst", where="Bangalore", page=2, max_days_old=30)
    req = seen[0]
    assert req.method == "POST" and req.url.host == "in.jooble.org" and req.url.path == "/api/jbl-secret"
    assert json.loads(req.content) == {"keywords": "data analyst", "location": "Bangalore", "page": "2", "datecreatedfrom": "2026-11-14"}
    assert page.count == 321 and len(page.results) == 1 and page.provider == "jooble"


def test_jooble_errors_are_classified_and_keyless(jooble_settings):
    client = jooble_client(jooble_settings, lambda r: httpx.Response(403))
    with pytest.raises(JobsApiError) as err:
        client.search(country="in", what="x", where="Bangalore")
    assert err.value.kind == "auth" and "jbl-secret" not in str(err.value)


def test_jooble_unexpected_shape_is_a_server_error(jooble_settings):
    client = jooble_client(jooble_settings, lambda r: httpx.Response(200, json={"items": []}))
    with pytest.raises(JobsApiError) as err:
        client.search(country="in", what="x", where="Bangalore")
    assert err.value.kind == "server"


def test_jooble_without_key_raises_auth_without_calling(settings):
    calls = []
    client = jooble_client(settings, lambda r: calls.append(r) or httpx.Response(200))
    with pytest.raises(JobsApiError):
        client.search(country="in", what="x", where="Bangalore")
    assert calls == []


def test_jooble_uses_the_country_site(jooble_settings):
    hosts = []
    client = jooble_client(jooble_settings, lambda r: hosts.append(r.url.host) or httpx.Response(200, json={"totalCount": 0, "jobs": []}))
    client.search(country="US", what="software engineer", where="Austin")
    assert hosts == ["us.jooble.org"]


def test_jooble_key_in_url_is_redacted():
    assert "jbl-secret" not in redact("POST https://us.jooble.org/api/jbl-secret failed")


# ---------- Jooble normalization ----------

def test_jooble_record_normalizes_and_passes_city_filter():
    p = normalize_record(jooble_job(1), query="data analyst", fetch_round=0, country="in", provider="jooble")
    assert p.posting_id == "jbl_5001" and p.source == "jooble"
    assert p.title == "Data Analyst" and "<b>" not in p.description
    assert p.salary.raw_text == "₹6,00,000 - ₹9,00,000 a year" and p.salary.raw_min is None
    assert not p.salary.is_predicted
    assert p.created_at is not None and p.created_at.year == 2026
    r = process_batch([{"query": "q", "provider": "jooble", "record": jooble_job(1)}], plan=PLAN,
                      max_days_old=90, fetch_round=0, existing={})
    assert list(r.new_postings) == ["jbl_5001"]


def test_jooble_record_without_id_uses_link_hash():
    a = normalize_record(jooble_job(1, id=None), query="q", fetch_round=0, country="in", provider="jooble")
    b = normalize_record(jooble_job(1, id=None), query="q", fetch_round=0, country="in", provider="jooble")
    assert a.posting_id == b.posting_id and a.posting_id.startswith("jbl_")


def test_cross_provider_duplicates_are_merged():
    adz = adzuna_record(1, company="Jooble Employer 1", title="Data Analyst", city="Bengaluru")
    jbl = jooble_job(1)
    r = process_batch(
        [{"query": "q", "provider": "adzuna", "record": adz}, {"query": "q", "provider": "jooble", "record": jbl}],
        plan=PLAN, max_days_old=30, fetch_round=0, existing={},
    )
    # Same employer + title + location label differ ("Bengaluru, Karnataka" in both) -> one posting.
    assert len(r.new_postings) == 1 and r.duplicates == 1


# ---------- call budget ----------

def test_budget_counts_every_http_attempt_and_stops_at_limit(tmp_path):
    settings = Settings(_env_file=None, adzuna_app_id="i", adzuna_app_key="k")
    budget = CallBudget(tmp_path / "usage.json", {"adzuna": 3})
    api = MockAdzuna(default=[adzuna_record(1)], errors={("x", 1): [500]})
    client = AdzunaClient(settings, http=httpx.Client(transport=httpx.MockTransport(api.handler)), backoff_base=0, budget=budget)

    client.search(country="in", what="x", where="Bangalore")   # 500 then 200: 2 calls
    assert budget.used("adzuna") == 2
    client.search(country="in", what="y", where="Bangalore")   # 1 call
    with pytest.raises(JobsApiError) as err:
        client.search(country="in", what="z", where="Bangalore")
    assert err.value.kind == "budget"
    assert len(api.requests) == 3  # the over-budget search never reached the API
    # The counter persists across instances (process restarts).
    assert CallBudget(tmp_path / "usage.json", {"adzuna": 3}).remaining("adzuna") == 0


def test_zero_budget_means_unlimited(tmp_path):
    budget = CallBudget(tmp_path / "u.json", {"adzuna": 0})
    for _ in range(30):
        budget.spend("adzuna")
    assert budget.remaining("adzuna") is None


# ---------- cache ----------

class CountingSource:
    name = "adzuna"

    def __init__(self):
        self.calls = 0

    def search(self, **kwargs):
        self.calls += 1
        return JobsPage(results=[adzuna_record(1)], count=1, provider="adzuna")


def test_cache_replays_identical_searches(tmp_path):
    inner = CountingSource()
    cached = CachedSource(inner, tmp_path, ttl_hours=1)
    first = cached.search(country="in", what="Data Analyst", where="Bangalore", page=1, max_days_old=30, what_exclude=None)
    again = cached.search(country="in", what="data analyst", where="bangalore", page=1, max_days_old=30, what_exclude=None)
    other = cached.search(country="in", what="data analyst", where="bangalore", page=2, max_days_old=30, what_exclude=None)
    assert inner.calls == 2
    assert not first.cached and again.cached and not other.cached


def test_cache_ttl_zero_always_calls(tmp_path):
    inner = CountingSource()
    cached = CachedSource(inner, tmp_path, ttl_hours=0)
    for _ in range(2):
        cached.search(country="in", what="x", where="y", page=1, max_days_old=30, what_exclude=None)
    assert inner.calls == 2


def test_cache_does_not_store_failures(tmp_path):
    class Failing:
        name = "adzuna"

        def search(self, **kwargs):
            raise JobsApiError("timeout", "slow", provider="adzuna")

    with pytest.raises(JobsApiError):
        CachedSource(Failing(), tmp_path, 1).search(country="in", what="x", where="y")
    assert list(tmp_path.glob("*.json")) == []


# ---------- fallback ----------

class Stub:
    def __init__(self, name, error=None):
        self.name, self.error, self.calls = name, error, 0

    def search(self, **kwargs):
        self.calls += 1
        if self.error:
            raise JobsApiError(self.error, f"{self.name} {self.error}", provider=self.name)
        return JobsPage(results=[{}], count=1, provider=self.name)


@pytest.mark.parametrize("kind", ["budget", "auth", "rate_limit"])
def test_fallback_switches_on_quota_and_credential_errors(kind):
    primary, backup = Stub("adzuna", kind), Stub("jooble")
    page = FallbackSource([primary, backup]).search(country="in", what="x", where="y")
    assert page.provider == "jooble" and backup.calls == 1


def test_fallback_does_not_switch_on_timeouts():
    primary, backup = Stub("adzuna", "timeout"), Stub("jooble")
    with pytest.raises(JobsApiError) as err:
        FallbackSource([primary, backup]).search(country="in", what="x", where="y")
    assert err.value.kind == "timeout" and backup.calls == 0


def test_fallback_reports_both_errors_when_all_fail():
    with pytest.raises(JobsApiError) as err:
        FallbackSource([Stub("adzuna", "budget"), Stub("jooble", "auth")]).search(country="in", what="x", where="y")
    assert "adzuna budget" in str(err.value) and "jooble auth" in str(err.value)


def test_build_jobs_source_respects_provider_order(tmp_path):
    s = Settings(_env_file=None, jobs_providers="jooble, adzuna", jobs_cache_dir=tmp_path, jobs_cache_enabled=False)
    source = build_jobs_source(s)
    assert [x.name for x in source.sources] == ["jooble", "adzuna"]


def test_missing_credentials_cover_configured_providers():
    s = Settings(_env_file=None, google_api_key="AIzaX", jooble_api_key="k")
    assert s.missing_credentials() == ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"]
    assert s.has_jobs_source()
    assert not Settings(_env_file=None).has_jobs_source()


def test_cache_key_changes_when_jooble_host_changes(tmp_path):
    a = Settings(_env_file=None, jooble_api_key="k", jooble_base_url="https://jooble.org/api")
    b = Settings(_env_file=None, jooble_api_key="k")
    pa = CachedSource(JoobleClient(a), tmp_path, 1)._key({"what": "x"})
    pb = CachedSource(JoobleClient(b), tmp_path, 1)._key({"what": "x"})
    assert pa != pb
