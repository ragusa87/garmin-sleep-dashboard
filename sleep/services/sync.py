"""Synchronisation incrémentale, partagée par `sync_garmin` et le bouton du tableau de bord.

Personal API (GARMIN_PERSONAL_API_KEY) en priorité, sinon session garminconnect.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from garmin_sleep.models import Activity, DailySummary, SleepNight

from .. import models as orm
from . import store

OVERLAP_DAYS = 2  # Garmin peut finaliser une nuit ou une journée après coup
INITIAL_DAYS = 365

Fetch = Callable[[date, date], tuple[list[SleepNight], list[DailySummary]]]
FetchActivities = Callable[[date, date], tuple[list[Activity], dict[date, float]]]


@dataclass(frozen=True)
class Fetchers:
    sleep: Fetch
    activities: FetchActivities


@dataclass(frozen=True)
class SyncResult:
    start: date
    end: date
    nights: int
    days: int
    activities: int = 0
    vo2max: int = 0


def catch_up_start(
    last_date: date | None,
    today: date,
    overlap: int = OVERLAP_DAYS,
    initial_days: int = INITIAL_DAYS,
) -> date:
    if last_date is None:
        return today - timedelta(days=initial_days - 1)
    return min(last_date - timedelta(days=overlap), today)


def last_stored_date() -> date | None:
    return (
        orm.SleepNight.objects.order_by("-calendar_date")
        .values_list("calendar_date", flat=True)
        .first()
    )


def last_activity_date() -> date | None:
    last = orm.Activity.objects.order_by("-start_gmt").values_list("start_gmt", flat=True).first()
    return last.date() if last else None


def make_fetch(settings) -> Fetchers:
    if settings.GARMIN_PERSONAL_API_KEY:
        from .personal_api import PersonalApiClient, fetch_activities, fetch_range

        client = PersonalApiClient(
            settings.GARMIN_PERSONAL_API_KEY, settings.GARMIN_PERSONAL_TOKEN_CACHE
        )
    else:
        from .garmin_api import connect_client, fetch_activities, fetch_range

        client = connect_client(
            settings.GARMIN_EMAIL, settings.GARMIN_PASSWORD, settings.GARMIN_TOKENSTORE
        )
    return Fetchers(
        sleep=lambda start, end: fetch_range(client, start, end),
        activities=lambda start, end: fetch_activities(client, start, end),
    )


def run_sync(fetchers: Fetchers, today: date, days: int | None = None) -> SyncResult:
    """`days` impose une fenêtre fixe ; sinon chaque flux (sommeil, activités) reprend
    depuis sa propre dernière date en base."""
    if days is not None:
        sleep_start = activity_start = today - timedelta(days=days - 1)
    else:
        sleep_start = catch_up_start(last_stored_date(), today)
        activity_start = catch_up_start(last_activity_date(), today)
    nights, summaries = fetchers.sleep(sleep_start, today)
    activities, vo2max = fetchers.activities(activity_start, today)
    return SyncResult(
        start=min(sleep_start, activity_start),
        end=today,
        nights=store.upsert_nights(nights, orm.Source.API),
        days=store.upsert_days(summaries, orm.Source.API),
        activities=store.upsert_activities(activities, orm.Source.API),
        vo2max=store.upsert_vo2max(vo2max, orm.Source.API),
    )
