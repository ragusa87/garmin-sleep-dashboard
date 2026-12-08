"""Écriture en base : upsert idempotent par calendar_date (ou activity_id).

Point d'entrée unique pour les deux sources (zip GDPR et API Garmin Connect) :
les deux produisent des dataclasses garmin_sleep.models, stockées ici.
"""

from __future__ import annotations

from datetime import date

from django.db import transaction

from garmin_sleep.models import Activity, DailySummary, SleepNight

from .. import models as orm
from ..converters import activity_to_fields, day_to_fields, night_to_fields


def _merge_upsert(
    model, key_value, fields: dict, source: str, key: str = "calendar_date"
) -> None:
    """Le dernier écrit gagne, sauf qu'une valeur absente (None) n'efface pas l'existante.

    La Personal API omet des champs présents dans l'export zip (restlessMomentCount,
    sous-scores) : une synchro ne doit pas dégrader une nuit déjà importée.
    """
    existing = model.objects.filter(**{key: key_value}).first()
    if existing is not None:
        fields = {
            k: (getattr(existing, k) if v is None else v) for k, v in fields.items()
        }
    model.objects.update_or_create(**{key: key_value}, defaults={**fields, "source": source})


@transaction.atomic
def upsert_nights(nights: list[SleepNight], source: str) -> int:
    """Insère ou met à jour chaque nuit ; retourne le nombre de lignes touchées."""
    for night in nights:
        _merge_upsert(orm.SleepNight, night.calendar_date, night_to_fields(night), source)
    return len(nights)


@transaction.atomic
def upsert_days(days: list[DailySummary], source: str) -> int:
    for day in days:
        _merge_upsert(orm.DailySummary, day.calendar_date, day_to_fields(day), source)
    return len(days)


@transaction.atomic
def upsert_activities(activities: list[Activity], source: str) -> int:
    """Upsert par activity_id : une activité vue dans le zip puis l'API reste unique."""
    for act in activities:
        _merge_upsert(
            orm.Activity, act.activity_id, activity_to_fields(act), source, key="activity_id"
        )
    return len(activities)


@transaction.atomic
def upsert_vo2max(values: dict[date, float], source: str) -> int:
    for cal, value in values.items():
        _merge_upsert(orm.Vo2Max, cal, {"value": value}, source)
    return len(values)
