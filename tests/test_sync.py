"""Synchronisation incrémentale : fenêtre calculée depuis la base, fetch simulé."""

from datetime import date
from types import SimpleNamespace

import pytest

from sleep import models as orm
from sleep.services import store
from sleep.services.personal_api import PersonalApiClient
from sleep.services.sync import Fetchers, catch_up_start, make_fetch, run_sync
from test_store import make_activity, make_day, make_night

TODAY = date(2026, 12, 4)


def test_catch_up_start_overlaps_last_date():
    assert catch_up_start(date(2026, 12, 1), TODAY) == date(2026, 11, 29)


def test_catch_up_start_empty_db_backfills_initial_window():
    assert catch_up_start(None, TODAY, initial_days=365) == date(2025, 12, 5)


def test_catch_up_start_never_after_today():
    assert catch_up_start(date(2026, 12, 10), TODAY) == TODAY


class RecordingFetch:
    def __init__(self, *result):
        self.result = result or ([], [])
        self.calls = []

    def __call__(self, start, end):
        self.calls.append((start, end))
        return self.result


def fetchers(sleep=None, activities=None) -> Fetchers:
    return Fetchers(sleep=sleep or RecordingFetch(), activities=activities or RecordingFetch([], {}))


@pytest.mark.django_db
def test_run_sync_resumes_from_last_stored_night_and_upserts_as_api():
    store.upsert_nights([make_night("2026-11-30")], source="zip")
    fetch = RecordingFetch([make_night("2026-12-04")], [make_day("2026-12-04")])
    result = run_sync(fetchers(sleep=fetch), TODAY)
    assert fetch.calls == [(date(2026, 11, 28), TODAY)]
    assert (result.nights, result.days) == (1, 1)
    assert orm.SleepNight.objects.get(calendar_date=date(2026, 12, 4)).source == "api"
    assert orm.SleepNight.objects.get(calendar_date=date(2026, 11, 30)).source == "zip"


@pytest.mark.django_db
def test_run_sync_fixed_window_when_days_given():
    sleep_fetch, activity_fetch = RecordingFetch(), RecordingFetch([], {})
    run_sync(fetchers(sleep_fetch, activity_fetch), TODAY, days=7)
    assert sleep_fetch.calls == activity_fetch.calls == [(date(2026, 11, 28), TODAY)]


@pytest.mark.django_db
def test_run_sync_activities_resume_independently_from_sleep():
    store.upsert_nights([make_night("2026-12-03")], source="api")
    sleep_fetch = RecordingFetch()
    activity_fetch = RecordingFetch([make_activity(7)], {date(2026, 12, 1): 46.0})
    result = run_sync(fetchers(sleep_fetch, activity_fetch), TODAY)
    assert sleep_fetch.calls == [(date(2026, 12, 1), TODAY)]
    assert activity_fetch.calls == [(date(2025, 12, 5), TODAY)]
    assert (result.activities, result.vo2max) == (1, 1)
    assert result.start == date(2025, 12, 5)
    assert orm.Activity.objects.get().source == "api"

    activity_fetch.calls.clear()
    run_sync(fetchers(RecordingFetch(), activity_fetch), TODAY)
    assert activity_fetch.calls == [(date(2026, 11, 1), TODAY)]


def test_make_fetch_prefers_personal_api_key(tmp_path, monkeypatch):
    seen = {}

    def fake_fetch_range(client, start, end):
        seen["client"] = client
        return [], []

    def fake_fetch_activities(client, start, end):
        seen["activities_client"] = client
        return [], {}

    monkeypatch.setattr("sleep.services.personal_api.fetch_range", fake_fetch_range)
    monkeypatch.setattr("sleep.services.personal_api.fetch_activities", fake_fetch_activities)
    settings = SimpleNamespace(
        GARMIN_PERSONAL_API_KEY="k",
        GARMIN_PERSONAL_TOKEN_CACHE=str(tmp_path / "t.json"),
    )
    fetch = make_fetch(settings)
    fetch.sleep(TODAY, TODAY)
    fetch.activities(TODAY, TODAY)
    assert isinstance(seen["client"], PersonalApiClient)
    assert seen["activities_client"] is seen["client"]
