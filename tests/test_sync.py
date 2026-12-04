"""Synchronisation incrémentale : fenêtre calculée depuis la base, fetch simulé."""

from datetime import date
from types import SimpleNamespace

import pytest

from sleep import models as orm
from sleep.services import store
from sleep.services.personal_api import PersonalApiClient
from sleep.services.sync import catch_up_start, make_fetch, run_sync
from test_store import make_day, make_night

TODAY = date(2026, 12, 4)


def test_catch_up_start_overlaps_last_date():
    assert catch_up_start(date(2026, 12, 1), TODAY) == date(2026, 11, 29)


def test_catch_up_start_empty_db_backfills_initial_window():
    assert catch_up_start(None, TODAY, initial_days=365) == date(2025, 12, 5)


def test_catch_up_start_never_after_today():
    assert catch_up_start(date(2026, 12, 10), TODAY) == TODAY


class RecordingFetch:
    def __init__(self, nights=(), days=()):
        self.result = (list(nights), list(days))
        self.calls = []

    def __call__(self, start, end):
        self.calls.append((start, end))
        return self.result


@pytest.mark.django_db
def test_run_sync_resumes_from_last_stored_night_and_upserts_as_api():
    store.upsert_nights([make_night("2026-11-30")], source="zip")
    fetch = RecordingFetch(nights=[make_night("2026-12-04")], days=[make_day("2026-12-04")])
    result = run_sync(fetch, TODAY)
    assert fetch.calls == [(date(2026, 11, 28), TODAY)]
    assert (result.nights, result.days) == (1, 1)
    assert orm.SleepNight.objects.get(calendar_date=date(2026, 12, 4)).source == "api"
    assert orm.SleepNight.objects.get(calendar_date=date(2026, 11, 30)).source == "zip"


@pytest.mark.django_db
def test_run_sync_fixed_window_when_days_given():
    fetch = RecordingFetch()
    run_sync(fetch, TODAY, days=7)
    assert fetch.calls == [(date(2026, 11, 28), TODAY)]


def test_make_fetch_prefers_personal_api_key(tmp_path, monkeypatch):
    seen = {}

    def fake_fetch_range(client, start, end):
        seen["client"] = client
        return [], []

    monkeypatch.setattr("sleep.services.personal_api.fetch_range", fake_fetch_range)
    settings = SimpleNamespace(
        GARMIN_PERSONAL_API_KEY="k",
        GARMIN_PERSONAL_TOKEN_CACHE=str(tmp_path / "t.json"),
    )
    make_fetch(settings)(TODAY, TODAY)
    assert isinstance(seen["client"], PersonalApiClient)
