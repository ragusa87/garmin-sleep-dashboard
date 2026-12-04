"""Écriture en base : upsert idempotent par calendar_date.

Point d'entrée unique pour les deux sources (zip GDPR et API Garmin Connect) :
les deux produisent des dataclasses garmin_sleep.models, stockées ici.
"""

from __future__ import annotations

from django.db import transaction

from garmin_sleep.models import DailySummary, SleepNight

from .. import models as orm
from ..converters import day_to_fields, night_to_fields


def _merge_upsert(model, calendar_date, fields: dict, source: str) -> None:
    """Le dernier écrit gagne, sauf qu'une valeur absente (None) n'efface pas l'existante.

    La Personal API omet des champs présents dans l'export zip (restlessMomentCount,
    sous-scores) : une synchro ne doit pas dégrader une nuit déjà importée.
    """
    existing = model.objects.filter(calendar_date=calendar_date).first()
    if existing is not None:
        fields = {
            k: (getattr(existing, k) if v is None else v) for k, v in fields.items()
        }
    model.objects.update_or_create(
        calendar_date=calendar_date, defaults={**fields, "source": source}
    )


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
