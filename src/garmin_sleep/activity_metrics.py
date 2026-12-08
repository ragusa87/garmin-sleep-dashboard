"""Métriques d'activité physique : fonctions pures, fuseau et fenêtres en paramètres."""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from .models import Activity, DailySummary, SleepNight

FAMILY_LABELS_FR = {
    "running": "Course",
    "swimming": "Natation",
    "cycling": "Vélo",
    "strength": "Renforcement",
    "mobility": "Yoga / mobilité",
    "walking": "Marche / randonnée",
    "winter": "Sports d'hiver",
    "other": "Autre",
}

_STRENGTH_KEYS = {"hiit", "indoor_climbing", "bouldering", "rock_climbing", "climbing"}
_MOBILITY_KEYS = {"yoga", "pilates", "breathwork", "stretching", "mobility", "meditation"}
_WALKING_KEYS = {"walking", "hiking", "casual_walking", "speed_walking", "mountaineering"}


def sport_family(type_key: str) -> str:
    key = (type_key or "").lower()
    if "strength" in key or key in _STRENGTH_KEYS:
        return "strength"
    if key in _MOBILITY_KEYS:
        return "mobility"
    if "swim" in key:
        return "swimming"
    if "run" in key:
        return "running"
    if "cycl" in key or "bik" in key or "ride" in key:
        return "cycling"
    if key in _WALKING_KEYS or "walk" in key:
        return "walking"
    if "ski" in key or "snow" in key or "skat" in key:
        return "winter"
    return "other"


def local_date(activity: Activity, tz: ZoneInfo) -> date:
    return activity.start_gmt.astimezone(tz).date()


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def in_window(activities: list[Activity], tz: ZoneInfo, start: date, end: date) -> list[Activity]:
    return [a for a in activities if start <= local_date(a, tz) <= end]


@dataclass(frozen=True)
class WeekStats:
    week_start: date
    n: int
    hours: float
    load: float
    hours_by_family: dict[str, float]


def weekly_stats(
    activities: list[Activity], tz: ZoneInfo, start: date, end: date
) -> list[WeekStats]:
    """Une ligne par semaine (lundi) de start à end, semaines vides comprises."""
    buckets: dict[date, list[Activity]] = defaultdict(list)
    for a in in_window(activities, tz, start, end):
        buckets[week_start(local_date(a, tz))].append(a)
    weeks = []
    current = week_start(start)
    while current <= end:
        acts = buckets.get(current, [])
        by_family: dict[str, float] = defaultdict(float)
        for a in acts:
            by_family[sport_family(a.activity_type)] += a.duration_s / 3600
        weeks.append(
            WeekStats(
                week_start=current,
                n=len(acts),
                hours=sum(a.duration_s for a in acts) / 3600,
                load=sum(a.training_load or 0 for a in acts),
                hours_by_family=dict(by_family),
            )
        )
        current += timedelta(days=7)
    return weeks


def daily_load(activities: list[Activity], tz: ZoneInfo) -> dict[date, float]:
    loads: dict[date, float] = defaultdict(float)
    for a in activities:
        loads[local_date(a, tz)] += a.training_load or 0
    return dict(loads)


@dataclass(frozen=True)
class LoadPoint:
    day: date
    acute: float  # charge hebdomadaire, moyenne exponentielle sur ~7 jours
    chronic: float  # charge hebdomadaire, moyenne exponentielle sur ~28 jours
    ratio: float | None


def load_balance(
    activities: list[Activity],
    tz: ZoneInfo,
    start: date,
    end: date,
    acute_days: int = 7,
    chronic_days: int = 28,
) -> list[LoadPoint]:
    """Ratio charge aiguë / chronique (EWMA, proche du calcul Garmin) ; favorable ≈ 0,8–1,3.

    Ratio indéfini tant que l'historique couvre moins de `chronic_days` jours.
    """
    loads = daily_load(activities, tz)
    if not loads:
        return [LoadPoint(start + timedelta(days=i), 0, 0, None) for i in range((end - start).days + 1)]
    first = min(loads)
    alpha_a, alpha_c = 2 / (acute_days + 1), 2 / (chronic_days + 1)
    acute = chronic = 0.0
    points = []
    current = min(first, start)
    while current <= end:
        load = loads.get(current, 0)
        acute += (load - acute) * alpha_a
        chronic += (load - chronic) * alpha_c
        if current >= start:
            warm = (current - first).days >= chronic_days
            points.append(
                LoadPoint(
                    current,
                    acute * 7,
                    chronic * 7,
                    acute / chronic if warm and chronic > 0 else None,
                )
            )
        current += timedelta(days=1)
    return points


def weighted_intensity(day: DailySummary) -> int | None:
    """Minutes intensives au sens OMS : une minute vigoureuse compte double."""
    if day.moderate_min is None and day.vigorous_min is None:
        return None
    return (day.moderate_min or 0) + 2 * (day.vigorous_min or 0)


def intensity_per_week(
    days: dict[date, DailySummary], start: date, end: date
) -> float | None:
    """Moyenne hebdomadaire sur [start, end], rapportée aux jours mesurés."""
    values = [
        v
        for d, day in days.items()
        if start <= d <= end and (v := weighted_intensity(day)) is not None
    ]
    if not values:
        return None
    return sum(values) / len(values) * 7


def intensity_weeks(
    days: dict[date, DailySummary], start: date, end: date
) -> list[tuple[date, float]]:
    buckets: dict[date, list[int]] = defaultdict(list)
    for d, day in days.items():
        if start <= d <= end and (v := weighted_intensity(day)) is not None:
            buckets[week_start(d)].append(v)
    return [(w, sum(v) / len(v) * 7) for w, v in sorted(buckets.items())]


def steps_average(days: dict[date, DailySummary], start: date, end: date) -> float | None:
    values = [day.steps for d, day in days.items() if start <= d <= end and day.steps]
    return statistics.mean(values) if values else None


def zone_shares(activities: list[Activity]) -> tuple[float, ...] | None:
    totals = [0.0] * 5
    for a in activities:
        for i, s in enumerate(a.hr_zones_s[:5]):
            totals[i] += s or 0
    total = sum(totals)
    if total <= 0:
        return None
    return tuple(t / total for t in totals)


def weekday_counts(activities: list[Activity], tz: ZoneInfo) -> list[int]:
    counts = [0] * 7
    for a in activities:
        counts[local_date(a, tz).weekday()] += 1
    return counts


def hour_counts(activities: list[Activity], tz: ZoneInfo) -> list[int]:
    counts = [0] * 24
    for a in activities:
        counts[a.start_gmt.astimezone(tz).hour] += 1
    return counts


def top_weekdays_share(counts: list[int], top: int = 2) -> float | None:
    total = sum(counts)
    if not total:
        return None
    return sum(sorted(counts, reverse=True)[:top]) / total


def longest_gap(
    activities: list[Activity], tz: ZoneInfo, start: date, end: date
) -> tuple[date, int] | None:
    """Plus longue période sans séance dans [start, end] : (premier jour, nb de jours)."""
    dates = sorted({local_date(a, tz) for a in in_window(activities, tz, start, end)})
    if not dates:
        return None
    best: tuple[date, int] = (start, (dates[0] - start).days)
    for prev, nxt in zip(dates, dates[1:] + [end + timedelta(days=1)]):
        gap = (nxt - prev).days - 1
        if gap > best[1]:
            best = (prev + timedelta(days=1), gap)
    return best


def back_to_back_hard_days(
    activities: list[Activity], tz: ZoneInfo, start: date, end: date, threshold: float = 150
) -> int:
    loads = daily_load(in_window(activities, tz, start, end), tz)
    hard = {d for d, load in loads.items() if load >= threshold}
    return sum(1 for d in hard if d + timedelta(days=1) in hard)


def value_at(series: dict[date, float], on: date) -> float | None:
    """Dernière valeur connue à la date `on` (incluse)."""
    known = [d for d in series if d <= on]
    return series[max(known)] if known else None


@dataclass(frozen=True)
class SleepAfterLoad:
    hard_score: float | None
    rest_score: float | None
    n_hard: int
    n_rest: int


def sleep_after_load(
    nights: list[SleepNight],
    activities: list[Activity],
    tz: ZoneInfo,
    hard_threshold: float = 120,
) -> SleepAfterLoad:
    """Score de la nuit suivant une journée chargée vs une journée sans séance."""
    loads = daily_load(activities, tz)
    active_days = {local_date(a, tz) for a in activities}
    hard, rest = [], []
    if not active_days:
        return SleepAfterLoad(None, None, 0, 0)
    first, last = min(active_days), max(active_days)
    for n in nights:
        day_before = n.calendar_date - timedelta(days=1)
        if not (n.scores and n.scores.overall is not None and first <= day_before <= last):
            continue
        if loads.get(day_before, 0) >= hard_threshold:
            hard.append(n.scores.overall)
        elif day_before not in active_days:
            rest.append(n.scores.overall)
    return SleepAfterLoad(
        hard_score=statistics.mean(hard) if hard else None,
        rest_score=statistics.mean(rest) if rest else None,
        n_hard=len(hard),
        n_rest=len(rest),
    )
