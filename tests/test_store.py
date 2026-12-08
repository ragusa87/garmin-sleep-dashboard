"""Stockage SQLite : upsert idempotent et aller-retour ORM <-> dataclasses."""

from datetime import date, datetime, timezone

import pytest

from garmin_sleep.models import DailySummary, SleepNight, SleepScores
from sleep import models as orm
from sleep.converters import load_export_from_db
from sleep.services import store


def make_night(cal: str = "2026-07-18", **overrides) -> SleepNight:
    kwargs = dict(
        calendar_date=date.fromisoformat(cal),
        start_gmt=datetime(2026, 7, 17, 21, 30, tzinfo=timezone.utc),
        end_gmt=datetime(2026, 7, 18, 5, 30, tzinfo=timezone.utc),
        deep_s=4800,
        light_s=15000,
        rem_s=5400,
        awake_s=600,
        awake_count=1,
        avg_spo2=94.0,
        lowest_spo2=88,
        scores=SleepScores(overall=75, feedback="POSITIVE_DEEP_SLEEP"),
    )
    kwargs.update(overrides)
    return SleepNight(**kwargs)


def make_day(cal: str = "2026-07-18", **overrides) -> DailySummary:
    kwargs = dict(calendar_date=date.fromisoformat(cal), steps=8000, resting_hr=52)
    kwargs.update(overrides)
    return DailySummary(**kwargs)


@pytest.mark.django_db
def test_upsert_then_load_roundtrip():
    store.upsert_nights([make_night()], source="zip")
    store.upsert_days([make_day()], source="zip")

    export = load_export_from_db()
    assert export.nights == [make_night()]
    assert export.days == {date(2026, 7, 18): make_day()}


@pytest.mark.django_db
def test_upsert_is_idempotent_and_updates():
    store.upsert_nights([make_night(deep_s=100)], source="zip")
    store.upsert_nights([make_night(deep_s=200)], source="api")

    assert orm.SleepNight.objects.count() == 1
    row = orm.SleepNight.objects.get()
    assert row.deep_s == 200
    assert row.source == "api"


@pytest.mark.django_db
def test_night_without_scores_loads_as_none():
    store.upsert_nights([make_night(scores=None)], source="api")
    export = load_export_from_db()
    assert export.nights[0].scores is None


@pytest.mark.django_db
def test_upsert_missing_value_does_not_erase_existing():
    store.upsert_nights([make_night(restless_moments=40, deep_s=4800)], source="zip")
    store.upsert_nights([make_night(restless_moments=None, deep_s=5000)], source="api")
    obj = orm.SleepNight.objects.get()
    assert obj.restless_moments == 40
    assert obj.deep_s == 5000
    assert obj.source == "api"

    store.upsert_days([make_day(resting_hr=52, steps=8000)], source="zip")
    store.upsert_days([make_day(resting_hr=None, steps=9000)], source="api")
    day = orm.DailySummary.objects.get()
    assert (day.resting_hr, day.steps) == (52, 9000)


def make_activity(activity_id: int = 1, **overrides):
    from garmin_sleep.models import Activity

    kwargs = dict(
        activity_id=activity_id,
        start_gmt=datetime(2026, 11, 3, 16, 0, tzinfo=timezone.utc),
        activity_type="running",
        duration_s=3000.0,
        name="Footing",
        distance_m=8000.0,
        avg_hr=150.0,
        training_load=120.0,
        te_label="TEMPO",
        hr_zones_s=(0.0, 600.0, 1800.0, 600.0, 0.0),
        moderate_min=10,
        vigorous_min=30,
    )
    kwargs.update(overrides)
    return Activity(**kwargs)


@pytest.mark.django_db
def test_activity_roundtrip_and_upsert_by_activity_id():
    store.upsert_activities([make_activity(1), make_activity(2, activity_type="yoga")], "zip")
    store.upsert_activities([make_activity(1, name="Renommée")], "api")
    assert orm.Activity.objects.count() == 2
    export = load_export_from_db()
    first = export.activities[0]
    assert first == make_activity(1, name="Renommée")
    assert orm.Activity.objects.get(activity_id=1).source == "api"


@pytest.mark.django_db
def test_activity_upsert_none_keeps_stored_value():
    store.upsert_activities([make_activity(1)], "zip")
    store.upsert_activities([make_activity(1, training_load=None, hr_zones_s=())], "api")
    act = load_export_from_db().activities[0]
    assert act.training_load == 120.0
    assert act.hr_zones_s == (0.0, 600.0, 1800.0, 600.0, 0.0)


@pytest.mark.django_db
def test_vo2max_upsert_and_load():
    store.upsert_vo2max({date(2026, 11, 1): 45.0}, "zip")
    store.upsert_vo2max({date(2026, 11, 1): 46.0, date(2026, 11, 2): 46.0}, "api")
    assert load_export_from_db().vo2max == {date(2026, 11, 1): 46.0, date(2026, 11, 2): 46.0}
