from dataclasses import replace
from datetime import date

import pytest

from garmin_sleep import activity_tips as t
from garmin_sleep.activity_analysis import ActivityAnalysis
from garmin_sleep.activity_metrics import SleepAfterLoad


def make_analysis(**overrides) -> ActivityAnalysis:
    """ActivityAnalysis « saine » : aucune règle ne doit se déclencher."""
    defaults = dict(
        tz_name="Europe/Zurich",
        start=date(2026, 9, 1),
        end=date(2026, 11, 30),
        activities=[],
        weeks=[],
        load=[],
        intensity_weeks=[],
        steps_7d=[],
        vo2max=[],
        family_hours={},
        family_counts={},
        zone_shares=None,
        weekday_counts=[1] * 7,
        hour_counts=[0] * 24,
        sessions_per_week=4.0,
        hours_per_week=4.0,
        sessions_per_week_8w=4.0,
        strength_sessions_8w=16,
        intensity_min_week_4w=250.0,
        steps_avg_30d=10000.0,
        acwr_current=1.0,
        acwr_high_days_14d=0,
        acwr_low_days_28d=0,
        longest_gap_90d=(date(2026, 10, 1), 3),
        days_since_last=1,
        top2_weekday_share=0.3,
        n_sessions_13w=40,
        running_zone_shares_13w=(0.3, 0.5, 0.1, 0.08, 0.02),
        back_to_back_hard_60d=0,
        vo2max_latest=46.0,
        vo2max_prev_90d=46.0,
        sleep_after_load=SleepAfterLoad(75.0, 76.0, 20, 40),
    )
    defaults.update(overrides)
    return ActivityAnalysis(**defaults)


def test_healthy_analysis_triggers_nothing():
    assert t.generate_activity_tips(make_analysis()) == []


def test_every_rule_is_registered():
    names = {n for n in dir(t) if n.startswith("rule_")}
    assert {r.__name__ for r in t.RULES} == names


@pytest.mark.parametrize(
    "overrides,tip_id",
    [
        ({"intensity_min_week_4w": 120.0}, "low_intensity"),
        ({"acwr_current": 1.7}, "load_spike"),
        ({"acwr_high_days_14d": 3}, "load_spike"),
        ({"strength_sessions_8w": 0}, "no_strength"),
        ({"sessions_per_week_8w": 1.5}, "low_frequency"),
        ({"running_zone_shares_13w": (0.1, 0.3, 0.4, 0.15, 0.05)}, "easy_too_hard"),
        ({"steps_avg_30d": 5000.0}, "low_steps"),
        ({"vo2max_latest": 43.0}, "vo2max_drop"),
        ({"longest_gap_90d": (date(2026, 10, 1), 20)}, "long_gap"),
        ({"acwr_low_days_28d": 25}, "detraining"),
        ({"top2_weekday_share": 0.65}, "clustered_days"),
        ({"back_to_back_hard_60d": 4}, "back_to_back_hard"),
        ({"sleep_after_load": SleepAfterLoad(60.0, 70.0, 20, 40)}, "sleep_after_hard"),
        ({"vo2max_latest": 49.0}, "vo2max_up"),
    ],
)
def test_rule_triggers(overrides, tip_id):
    tips = t.generate_activity_tips(make_analysis(**overrides))
    assert tip_id in [tip.id for tip in tips]


def test_strength_priority_softer_when_some_sessions():
    [none] = [x for x in t.generate_activity_tips(make_analysis(strength_sessions_8w=0))]
    [some] = [x for x in t.generate_activity_tips(make_analysis(strength_sessions_8w=4))]
    assert (none.priority, some.priority) == (2, 3)


@pytest.mark.parametrize(
    "overrides",
    [
        {"intensity_min_week_4w": None},
        {"acwr_current": None},
        {"running_zone_shares_13w": None},
        {"steps_avg_30d": None},
        {"vo2max_latest": None},
        {"longest_gap_90d": None},
        {"top2_weekday_share": 0.9, "n_sessions_13w": 5},
        {"sleep_after_load": SleepAfterLoad(50.0, 80.0, 5, 40)},
    ],
)
def test_rules_silent_on_missing_or_insufficient_data(overrides):
    assert t.generate_activity_tips(make_analysis(**overrides)) == []


def test_tips_sorted_by_priority():
    a = replace(make_analysis(), intensity_min_week_4w=100.0, back_to_back_hard_60d=5, strength_sessions_8w=0)
    assert [x.priority for x in t.generate_activity_tips(a)] == [1, 2, 3]


def test_evidence_uses_french_decimal_comma():
    [spike] = t.generate_activity_tips(make_analysis(acwr_current=1.523))
    assert spike.evidence["Ratio actuel"] == "1,52"
