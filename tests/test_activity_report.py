import json
import re
from datetime import date
from zoneinfo import ZoneInfo

from garmin_sleep.activity_analysis import analyze_activities
from garmin_sleep.activity_report import build_activity_payload
from garmin_sleep.activity_tips import generate_activity_tips
from garmin_sleep.models import DailySummary, ExportData
from garmin_sleep.report import build_html

from test_activity_metrics import act

TZ = ZoneInfo("Europe/Zurich")


def _payload(activities=None):
    activities = activities or [
        act("2026-11-03", kind="running", distance_m=8000, avg_hr=150, te_label="TEMPO",
            hr_zones_s=(0, 600, 1800, 600, 0), name="Footing"),
        act("2026-11-05", kind="yoga", load=10),
        act("2026-11-10", kind="lap_swimming", load=60, distance_m=2000),
    ]
    days = {date(2026, 11, d): DailySummary(date(2026, 11, d), steps=9000, moderate_min=20) for d in range(1, 11)}
    export = ExportData(nights=[], days=days, activities=activities, vo2max={date(2026, 11, 3): 46.0})
    analysis = analyze_activities(export, TZ)
    return build_activity_payload(analysis, generate_activity_tips(analysis))


def test_payload_is_json_serializable_and_complete():
    payload = _payload()
    json.dumps(payload)
    assert payload["period"] == {"start": "2026-11-03", "end": "2026-11-10", "n_sessions": 3}
    assert [f["key"] for f in payload["families"]] == ["running", "mobility", "swimming"]
    assert payload["zones"] == [0, 20, 60, 20, 0]
    assert payload["vo2max"] == [["2026-11-03", 46.0]]
    assert payload["weekday"][1] == {"label": "Mardi", "n": 2}
    assert payload["summary"]["steps_avg_30d"] == 9000
    assert {t["id"] for t in payload["tips"]} >= {"no_strength"}


def test_recent_activities_newest_first_with_french_labels():
    recent = _payload()["recent"]
    assert [r["date"] for r in recent] == ["2026-11-10", "2026-11-05", "2026-11-03"]
    footing = recent[-1]
    assert footing["family"] == "Course"
    assert footing["name"] == "Footing"
    assert footing["distance_km"] == 8.0
    assert footing["effect"] == "Tempo"
    assert footing["time"] == "17:00"


def test_activity_html_selfcontained_and_escaped():
    payload = _payload([act("2026-11-03", name="</script><img src=x>")])
    html = build_html(payload, template_name="activities.html")
    assert "Analyse de vos activités" in html
    assert re.findall(r'(?:src|href)\s*=\s*["\']https?://', html) == []
    assert html.count("</script>") == html.count("<script")
    assert '"{{PAYLOAD}}"' not in html
