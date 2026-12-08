from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from garmin_sleep import activity_metrics as am
from garmin_sleep.models import Activity, DailySummary, SleepNight, SleepScores

TZ = ZoneInfo("Europe/Zurich")


def act(day: str, hour: int = 17, load: float = 100, kind: str = "running", **kw) -> Activity:
    start = datetime.fromisoformat(f"{day}T{hour:02d}:00:00").replace(tzinfo=TZ)
    return Activity(
        activity_id=hash((day, hour, kind)),
        start_gmt=start.astimezone(timezone.utc),
        activity_type=kind,
        duration_s=kw.pop("duration_s", 3600),
        training_load=load,
        **kw,
    )


def night(cal: str, score: int) -> SleepNight:
    d = date.fromisoformat(cal)
    start = datetime(d.year, d.month, d.day, tzinfo=timezone.utc) - timedelta(hours=2)
    return SleepNight(
        calendar_date=d,
        start_gmt=start,
        end_gmt=start + timedelta(hours=8),
        scores=SleepScores(overall=score),
    )


@pytest.mark.parametrize(
    "key,family",
    [
        ("running", "running"),
        ("track_running", "running"),
        ("lap_swimming", "swimming"),
        ("open_water_swimming", "swimming"),
        ("strength_training", "strength"),
        ("yoga", "mobility"),
        ("hiking", "walking"),
        ("road_biking", "cycling"),
        ("resort_skiing", "winter"),
        ("golf", "other"),
    ],
)
def test_sport_family(key, family):
    assert am.sport_family(key) == family


def test_local_date_uses_timezone():
    a = Activity(1, datetime(2026, 12, 1, 23, 30, tzinfo=timezone.utc), "running", 600)
    assert am.local_date(a, TZ) == date(2026, 12, 2)


def test_weekly_stats_includes_empty_weeks():
    acts = [act("2026-11-03"), act("2026-11-05", kind="yoga", load=10), act("2026-11-18")]
    weeks = am.weekly_stats(acts, TZ, date(2026, 11, 2), date(2026, 11, 22))
    assert [w.week_start for w in weeks] == [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16)]
    assert [w.n for w in weeks] == [2, 0, 1]
    assert weeks[0].load == 110
    assert weeks[0].hours_by_family == {"running": 1.0, "mobility": 1.0}


def test_load_balance_steady_load_gives_ratio_one():
    acts = [act((date(2026, 6, 1) + timedelta(days=i)).isoformat(), load=100) for i in range(150)]
    points = am.load_balance(acts, TZ, date(2026, 6, 1), date(2026, 10, 28))
    assert points[0].ratio is None
    assert points[-1].ratio == pytest.approx(1, abs=0.01)
    assert points[-1].acute == pytest.approx(700, rel=0.01)


def test_load_balance_spike_after_quiet_period():
    acts = [act((date(2026, 6, 1) + timedelta(days=i)).isoformat(), load=50) for i in range(0, 150, 2)]
    acts.append(act("2026-10-30", load=600))
    [p] = am.load_balance(acts, TZ, date(2026, 10, 30), date(2026, 10, 30))
    assert p.ratio > 1.5


def test_load_balance_without_activities():
    points = am.load_balance([], TZ, date(2026, 11, 1), date(2026, 11, 3))
    assert [p.ratio for p in points] == [None, None, None]


def test_weighted_intensity_counts_vigorous_double():
    assert am.weighted_intensity(DailySummary(date(2026, 1, 1), moderate_min=10, vigorous_min=5)) == 20
    assert am.weighted_intensity(DailySummary(date(2026, 1, 1))) is None


def test_intensity_per_week_scales_measured_days():
    days = {
        date(2026, 1, d): DailySummary(date(2026, 1, d), moderate_min=10, vigorous_min=5)
        for d in range(1, 15)
    }
    assert am.intensity_per_week(days, date(2026, 1, 1), date(2026, 1, 31)) == 140
    assert am.intensity_per_week(days, date(2026, 2, 1), date(2026, 2, 5)) is None


def test_intensity_weeks_grouped_by_monday():
    days = {date(2026, 1, d): DailySummary(date(2026, 1, d), moderate_min=30) for d in (5, 6, 12)}
    assert am.intensity_weeks(days, date(2026, 1, 1), date(2026, 1, 31)) == [
        (date(2026, 1, 5), 210),
        (date(2026, 1, 12), 210),
    ]


def test_steps_average_ignores_missing():
    days = {
        date(2026, 1, 1): DailySummary(date(2026, 1, 1), steps=10000),
        date(2026, 1, 2): DailySummary(date(2026, 1, 2), steps=None),
        date(2026, 1, 3): DailySummary(date(2026, 1, 3), steps=6000),
    }
    assert am.steps_average(days, date(2026, 1, 1), date(2026, 1, 3)) == 8000


def test_zone_shares():
    acts = [act("2026-11-03", hr_zones_s=(0, 100, 100, 0, 0)), act("2026-11-04", hr_zones_s=(0, 0, 200, 0, 0))]
    assert am.zone_shares(acts) == (0, 0.25, 0.75, 0, 0)
    assert am.zone_shares([act("2026-11-03")]) is None


def test_weekday_and_hour_counts():
    acts = [act("2026-11-03", hour=17), act("2026-11-10", hour=19), act("2026-11-06", hour=17)]
    assert am.weekday_counts(acts, TZ) == [0, 2, 0, 0, 1, 0, 0]
    assert am.hour_counts(acts, TZ)[17] == 2
    assert am.top_weekdays_share([0, 2, 0, 0, 1, 0, 0]) == 1
    assert am.top_weekdays_share([0] * 7) is None


def test_longest_gap_includes_trailing_days():
    acts = [act("2026-11-02"), act("2026-11-05"), act("2026-11-10")]
    assert am.longest_gap(acts, TZ, date(2026, 11, 1), date(2026, 11, 30)) == (date(2026, 11, 11), 20)
    assert am.longest_gap(acts, TZ, date(2026, 11, 1), date(2026, 11, 10)) == (date(2026, 11, 6), 4)
    assert am.longest_gap([], TZ, date(2026, 11, 1), date(2026, 11, 10)) is None


def test_back_to_back_hard_days():
    acts = [act("2026-11-02", load=200), act("2026-11-03", load=160), act("2026-11-04", load=150), act("2026-11-06", load=300)]
    assert am.back_to_back_hard_days(acts, TZ, date(2026, 11, 1), date(2026, 11, 30)) == 2


def test_value_at_returns_last_known():
    series = {date(2026, 1, 1): 45.0, date(2026, 3, 1): 47.0}
    assert am.value_at(series, date(2026, 2, 15)) == 45.0
    assert am.value_at(series, date(2025, 12, 1)) is None


def test_sleep_after_load_compares_hard_and_rest_days():
    acts = [act("2026-11-02", load=200), act("2026-11-04", load=30), act("2026-11-08", load=150)]
    nights = [
        night("2026-11-01", 90),  # avant la première activité : ignorée
        night("2026-11-03", 60),
        night("2026-11-05", 75),  # séance légère : ni dure ni repos
        night("2026-11-07", 80),
        night("2026-11-09", 50),
    ]
    result = am.sleep_after_load(nights, acts, TZ)
    assert (result.hard_score, result.n_hard) == (55, 2)
    assert (result.rest_score, result.n_rest) == (80, 1)
