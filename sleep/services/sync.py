"""Synchronisation incrémentale, partagée par `sync_garmin` et le bouton du tableau de bord.

Personal API (GARMIN_PERSONAL_API_KEY) en priorité, sinon session garminconnect.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from garmin_sleep.models import DailySummary, SleepNight

from .. import models as orm
from . import store

OVERLAP_DAYS = 2  # Garmin peut finaliser une nuit ou une journée après coup
INITIAL_DAYS = 365

Fetch = Callable[[date, date], tuple[list[SleepNight], list[DailySummary]]]


@dataclass(frozen=True)
class SyncResult:
    start: date
    end: date
    nights: int
    days: int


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


def make_fetch(settings) -> Fetch:
    if settings.GARMIN_PERSONAL_API_KEY:
        from .personal_api import PersonalApiClient, fetch_range

        client = PersonalApiClient(
            settings.GARMIN_PERSONAL_API_KEY, settings.GARMIN_PERSONAL_TOKEN_CACHE
        )
    else:
        from .garmin_api import connect_client, fetch_range

        client = connect_client(
            settings.GARMIN_EMAIL, settings.GARMIN_PASSWORD, settings.GARMIN_TOKENSTORE
        )
    return lambda start, end: fetch_range(client, start, end)


def run_sync(fetch: Fetch, today: date, days: int | None = None) -> SyncResult:
    """`days` impose une fenêtre fixe ; sinon rattrapage depuis la dernière nuit en base."""
    if days is not None:
        start = today - timedelta(days=days - 1)
    else:
        start = catch_up_start(last_stored_date(), today)
    nights, summaries = fetch(start, today)
    return SyncResult(
        start=start,
        end=today,
        nights=store.upsert_nights(nights, orm.Source.API),
        days=store.upsert_days(summaries, orm.Source.API),
    )
