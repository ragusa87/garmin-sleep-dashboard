"""Orchestration : ExportData -> ActivityAnalysis unique pour conseils et rapport.

Les fenêtres des règles (4, 8, 13 semaines…) sont relatives au dernier jour
connu, comme pour le sommeil ; `days_limit` ne restreint que les graphiques.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from . import activity_metrics as am
from .metrics import rolling_mean
from .models import Activity, ExportData


@dataclass(frozen=True)
class ActivityAnalysis:
    tz_name: str
    start: date
    end: date
    activities: list[Activity]  # dans la période affichée
    weeks: list[am.WeekStats]
    load: list[am.LoadPoint]
    intensity_weeks: list[tuple[date, float]]
    steps_7d: list[tuple[date, float]]
    vo2max: list[tuple[date, float]]
    family_hours: dict[str, float]
    family_counts: dict[str, int]
    zone_shares: tuple[float, ...] | None
    weekday_counts: list[int]
    hour_counts: list[int]
    sessions_per_week: float
    hours_per_week: float
    sessions_per_week_8w: float
    strength_sessions_8w: int
    intensity_min_week_4w: float | None
    steps_avg_30d: float | None
    acwr_current: float | None
    acwr_high_days_14d: int
    acwr_low_days_28d: int
    longest_gap_90d: tuple[date, int] | None
    days_since_last: int | None
    top2_weekday_share: float | None
    n_sessions_13w: int
    running_zone_shares_13w: tuple[float, ...] | None
    back_to_back_hard_60d: int
    vo2max_latest: float | None
    vo2max_prev_90d: float | None
    sleep_after_load: am.SleepAfterLoad


def reference_date(export: ExportData, tz: ZoneInfo) -> date | None:
    candidates = [max(am.local_date(a, tz) for a in export.activities)] if export.activities else []
    candidates += [max(export.days)] if export.days else []
    return max(candidates) if candidates else None


def analyze_activities(
    export: ExportData, tz: ZoneInfo, days_limit: int | None = None
) -> ActivityAnalysis | None:
    end = reference_date(export, tz)
    if end is None or not export.activities:
        return None
    acts = sorted(export.activities, key=lambda a: a.start_gmt)
    first = am.local_date(acts[0], tz)
    start = end - timedelta(days=days_limit - 1) if days_limit else first
    shown = am.in_window(acts, tz, start, end)

    family_hours: dict[str, float] = {}
    family_counts: dict[str, int] = {}
    for a in shown:
        fam = am.sport_family(a.activity_type)
        family_hours[fam] = family_hours.get(fam, 0) + a.duration_s / 3600
        family_counts[fam] = family_counts.get(fam, 0) + 1

    n_weeks = max(((end - max(start, first)).days + 1) / 7, 1)
    last_8w = am.in_window(acts, tz, end - timedelta(weeks=8) + timedelta(days=1), end)
    last_13w = am.in_window(acts, tz, end - timedelta(weeks=13) + timedelta(days=1), end)
    load = am.load_balance(acts, tz, start, end)
    recent_load = {p.day: p.ratio for p in am.load_balance(acts, tz, end - timedelta(days=27), end)}
    steps = [(d, float(s.steps)) for d, s in sorted(export.days.items()) if start <= d <= end and s.steps]

    return ActivityAnalysis(
        tz_name=str(tz),
        start=start,
        end=end,
        activities=shown,
        weeks=am.weekly_stats(acts, tz, start, end),
        load=load,
        intensity_weeks=am.intensity_weeks(export.days, start, end),
        steps_7d=rolling_mean(steps, 7),
        vo2max=sorted((d, v) for d, v in export.vo2max.items() if start <= d <= end),
        family_hours=family_hours,
        family_counts=family_counts,
        zone_shares=am.zone_shares(shown),
        weekday_counts=am.weekday_counts(shown, tz),
        hour_counts=am.hour_counts(shown, tz),
        sessions_per_week=len(shown) / n_weeks,
        hours_per_week=sum(a.duration_s for a in shown) / 3600 / n_weeks,
        sessions_per_week_8w=len(last_8w) / 8,
        strength_sessions_8w=sum(1 for a in last_8w if am.sport_family(a.activity_type) == "strength"),
        intensity_min_week_4w=am.intensity_per_week(export.days, end - timedelta(days=27), end),
        steps_avg_30d=am.steps_average(export.days, end - timedelta(days=29), end),
        acwr_current=recent_load.get(end),
        acwr_high_days_14d=sum(
            1 for d, r in recent_load.items() if r is not None and r > 1.5 and d > end - timedelta(days=14)
        ),
        acwr_low_days_28d=sum(1 for r in recent_load.values() if r is not None and r < 0.8),
        longest_gap_90d=am.longest_gap(acts, tz, end - timedelta(days=89), end),
        days_since_last=(end - am.local_date(acts[-1], tz)).days,
        top2_weekday_share=am.top_weekdays_share(am.weekday_counts(last_13w, tz)),
        n_sessions_13w=len(last_13w),
        running_zone_shares_13w=am.zone_shares(
            [a for a in last_13w if am.sport_family(a.activity_type) == "running"]
        ),
        back_to_back_hard_60d=am.back_to_back_hard_days(acts, tz, end - timedelta(days=59), end),
        vo2max_latest=am.value_at(export.vo2max, end),
        vo2max_prev_90d=am.value_at(export.vo2max, end - timedelta(days=90)),
        sleep_after_load=am.sleep_after_load(export.nights, acts, tz),
    )
