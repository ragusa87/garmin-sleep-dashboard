"""ActivityAnalysis -> payload JSON du tableau de bord d'activités."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from .activity_analysis import ActivityAnalysis
from .activity_metrics import FAMILY_LABELS_FR, sport_family
from .report import WEEKDAYS_FR
from .tips import Tip

TE_LABELS_FR = {
    "RECOVERY": "Récupération",
    "AEROBIC_BASE": "Base aérobie",
    "TEMPO": "Tempo",
    "LACTATE_THRESHOLD": "Seuil",
    "VO2MAX": "VO2max",
    "ANAEROBIC_CAPACITY": "Anaérobie",
    "SPRINT": "Sprint",
}

RECENT_COUNT = 20


def _r(value: float | None, digits: int = 1) -> float | None:
    return round(value, digits) if value is not None else None


def build_activity_payload(a: ActivityAnalysis, tips: list[Tip]) -> dict:
    families = sorted(a.family_hours, key=lambda f: -a.family_hours[f])
    tz = ZoneInfo(a.tz_name)
    recent = []
    for act in reversed(a.activities[-RECENT_COUNT:]):
        local = act.start_gmt.astimezone(tz)
        recent.append(
            {
                "date": local.date().isoformat(),
                "time": local.strftime("%H:%M"),
                "family": FAMILY_LABELS_FR[sport_family(act.activity_type)],
                "name": act.name or act.activity_type,
                "duration_min": round(act.duration_s / 60),
                "distance_km": _r(act.distance_m / 1000, 2) if act.distance_m else None,
                "avg_hr": round(act.avg_hr) if act.avg_hr else None,
                "load": round(act.training_load) if act.training_load else None,
                "effect": TE_LABELS_FR.get(act.te_label or "", "—"),
            }
        )
    return {
        "tz": a.tz_name,
        "period": {
            "start": a.start.isoformat(),
            "end": a.end.isoformat(),
            "n_sessions": len(a.activities),
        },
        "summary": {
            "sessions_per_week": _r(a.sessions_per_week),
            "hours_per_week": _r(a.hours_per_week),
            "intensity_min_week_4w": _r(a.intensity_min_week_4w, 0),
            "steps_avg_30d": _r(a.steps_avg_30d, 0),
            "acwr_current": _r(a.acwr_current, 2),
            "vo2max_latest": a.vo2max_latest,
            "strength_sessions_8w": a.strength_sessions_8w,
            "days_since_last": a.days_since_last,
        },
        "families": [
            {
                "key": f,
                "label": FAMILY_LABELS_FR[f],
                "count": a.family_counts.get(f, 0),
                "hours": round(a.family_hours[f], 1),
            }
            for f in families
        ],
        "weeks": [
            {
                "week": w.week_start.isoformat(),
                "n": w.n,
                "hours": round(w.hours, 2),
                "load": round(w.load),
                "by_family": {f: round(h, 2) for f, h in w.hours_by_family.items()},
            }
            for w in a.weeks
        ],
        "load": [
            [p.day.isoformat(), round(p.acute), round(p.chronic), _r(p.ratio, 2)] for p in a.load
        ],
        "intensity_weeks": [[w.isoformat(), round(v)] for w, v in a.intensity_weeks],
        "steps_7d": [[d.isoformat(), round(v)] for d, v in a.steps_7d],
        "vo2max": [[d.isoformat(), v] for d, v in a.vo2max],
        "zones": [round(z * 100, 1) for z in a.zone_shares] if a.zone_shares else None,
        "weekday": [{"label": WEEKDAYS_FR[i], "n": n} for i, n in enumerate(a.weekday_counts)],
        "hours": a.hour_counts,
        "recent": recent,
        "tips": [
            {
                "id": t.id,
                "priority": t.priority,
                "title": t.title,
                "body": t.body,
                "evidence": t.evidence,
            }
            for t in tips
        ],
    }
