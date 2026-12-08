from datetime import date
from zoneinfo import ZoneInfo

from garmin_sleep.activity_analysis import analyze_activities, reference_date
from garmin_sleep.models import DailySummary, ExportData

from test_activity_metrics import act

TZ = ZoneInfo("Europe/Zurich")


def export_with(activities, days=None, vo2max=None):
    return ExportData(nights=[], days=days or {}, activities=activities, vo2max=vo2max or {})


def test_no_activities_returns_none():
    assert analyze_activities(export_with([]), TZ) is None


def test_reference_date_is_latest_of_activities_and_days():
    export = export_with(
        [act("2026-11-20")], days={date(2026, 11, 25): DailySummary(date(2026, 11, 25))}
    )
    assert reference_date(export, TZ) == date(2026, 11, 25)


def test_analysis_aggregates_period_and_recent_windows():
    acts = [act(f"2026-11-{d:02d}", kind="running") for d in (3, 6, 10, 13, 17, 20, 24, 27)]
    acts.append(act("2026-11-25", kind="strength_training", load=40))
    days = {
        date(2026, 11, d): DailySummary(date(2026, 11, d), steps=9000, moderate_min=10, vigorous_min=10)
        for d in range(1, 28)
    }
    a = analyze_activities(
        export_with(acts, days, {date(2026, 8, 1): 44.0, date(2026, 11, 20): 46.0}), TZ
    )
    assert a.end == date(2026, 11, 27)
    assert a.start == date(2026, 11, 3)
    assert a.family_counts == {"running": 8, "strength": 1}
    assert a.strength_sessions_8w == 1
    assert a.sessions_per_week_8w == 9 / 8
    assert a.intensity_min_week_4w == 210
    assert a.steps_avg_30d == 9000
    assert a.days_since_last == 0
    assert a.vo2max_latest == 46.0
    assert a.vo2max_prev_90d == 44.0
    assert a.weekday_counts[1] == 4  # mardis
    assert a.load[-1].day == date(2026, 11, 27)


def test_days_limit_only_restricts_displayed_period():
    acts = [act("2026-09-01"), act("2026-11-20"), act("2026-11-27")]
    a = analyze_activities(export_with(acts), TZ, days_limit=14)
    assert a.start == date(2026, 11, 14)
    assert len(a.activities) == 2
    assert a.longest_gap_90d[1] > 14
