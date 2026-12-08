"""Lecture tolérante de l'export Garmin (zip GDPR) en mémoire."""

from __future__ import annotations

import fnmatch
import json
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

from .models import Activity, DailySummary, ExportData, SleepNight, SleepScores

SLEEP_GLOB = "DI_CONNECT/DI-Connect-Wellness/*_sleepData.json"
UDS_GLOB = "DI_CONNECT/DI-Connect-Aggregator/UDSFile_*.json"
ACTIVITIES_GLOB = "DI_CONNECT/DI-Connect-Fitness/*_summarizedActivities.json"
MAXMET_GLOB = "DI_CONNECT/DI-Connect-Metrics/MetricsMaxMetData_*.json"


def _parse_gmt(ts: str) -> datetime:
    # Format Garmin : "2026-07-17T00:32:15.0"
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=timezone.utc)


def _parse_date(s: str) -> date:
    return date.fromisoformat(s)


def parse_sleep_records(raw: list[dict]) -> list[SleepNight]:
    nights = []
    for rec in raw:
        start = rec.get("sleepStartTimestampGMT")
        end = rec.get("sleepEndTimestampGMT")
        cal = rec.get("calendarDate")
        if not (start and end and cal):
            continue  # enregistrements vides du type {"retro": false}

        spo2 = rec.get("spo2SleepSummary") or {}
        raw_scores = rec.get("sleepScores")
        scores = None
        if raw_scores:
            scores = SleepScores(
                overall=raw_scores.get("overallScore"),
                quality=raw_scores.get("qualityScore"),
                duration=raw_scores.get("durationScore"),
                recovery=raw_scores.get("recoveryScore"),
                deep=raw_scores.get("deepScore"),
                rem=raw_scores.get("remScore"),
                feedback=raw_scores.get("feedback"),
                insight=raw_scores.get("insight"),
            )
        nights.append(
            SleepNight(
                calendar_date=_parse_date(cal),
                start_gmt=_parse_gmt(start),
                end_gmt=_parse_gmt(end),
                deep_s=rec.get("deepSleepSeconds") or 0,
                light_s=rec.get("lightSleepSeconds") or 0,
                rem_s=rec.get("remSleepSeconds"),
                awake_s=rec.get("awakeSleepSeconds") or 0,
                unmeasurable_s=rec.get("unmeasurableSeconds") or 0,
                awake_count=rec.get("awakeCount"),
                avg_sleep_stress=rec.get("avgSleepStress"),
                restless_moments=rec.get("restlessMomentCount"),
                avg_spo2=spo2.get("averageSPO2"),
                lowest_spo2=spo2.get("lowestSPO2"),
                avg_sleep_hr=spo2.get("averageHR"),
                scores=scores,
            )
        )
    return nights


def parse_uds_records(raw: list[dict]) -> list[DailySummary]:
    days = []
    for rec in raw:
        cal = rec.get("calendarDate")
        if not cal:
            continue
        stress = None
        for agg in (rec.get("allDayStress") or {}).get("aggregatorList", []):
            if agg.get("type") == "TOTAL":
                stress = agg.get("averageStressLevel")
                break
        bb = rec.get("bodyBattery") or {}
        resting_hr = rec.get("restingHeartRate")
        if not resting_hr:  # 0 = montre non portée
            resting_hr = None
        days.append(
            DailySummary(
                calendar_date=_parse_date(cal),
                resting_hr=resting_hr,
                steps=rec.get("totalSteps"),
                moderate_min=rec.get("moderateIntensityMinutes"),
                vigorous_min=rec.get("vigorousIntensityMinutes"),
                avg_stress=stress,
                bb_charged=bb.get("chargedValue"),
                bb_drained=bb.get("drainedValue"),
            )
        )
    return days


def _ms_to_s(value) -> float | None:
    return value / 1000 if value is not None else None


def parse_activity_records(raw: list[dict]) -> list[Activity]:
    """Export zip : durées et zones en ms, distance en cm, début en epoch ms."""
    activities = []
    for block in raw:
        for rec in (block or {}).get("summarizedActivitiesExport") or []:
            start = rec.get("startTimeGmt") or rec.get("beginTimestamp")
            if not (rec.get("activityId") and start and rec.get("activityType")):
                continue
            distance = rec.get("distance")
            activities.append(
                Activity(
                    activity_id=int(rec["activityId"]),
                    start_gmt=datetime.fromtimestamp(start / 1000, tz=timezone.utc),
                    activity_type=rec["activityType"],
                    duration_s=_ms_to_s(rec.get("duration")) or 0.0,
                    name=rec.get("name"),
                    distance_m=distance / 100 if distance is not None else None,
                    avg_hr=rec.get("avgHr"),
                    max_hr=rec.get("maxHr"),
                    aerobic_te=rec.get("aerobicTrainingEffect"),
                    anaerobic_te=rec.get("anaerobicTrainingEffect"),
                    training_load=rec.get("activityTrainingLoad"),
                    te_label=rec.get("trainingEffectLabel"),
                    hr_zones_s=tuple(
                        _ms_to_s(rec.get(f"hrTimeInZone_{i}")) or 0.0 for i in range(1, 6)
                    ),
                    moderate_min=rec.get("moderateIntensityMinutes"),
                    vigorous_min=rec.get("vigorousIntensityMinutes"),
                )
            )
    return activities


def _calendar_date(value) -> date | None:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date()
    if isinstance(value, str):
        return _parse_date(value[:10])
    return None


def parse_maxmet_records(raw: list[dict]) -> dict[date, float]:
    """VO2max course (le vélo a sa propre échelle, ignoré)."""
    values = {}
    for rec in raw:
        cal = _calendar_date(rec.get("calendarDate"))
        value = rec.get("vo2MaxValue")
        if cal and value and rec.get("sport", "RUNNING") == "RUNNING":
            values[cal] = float(value)
    return values


def load_export(zip_path: Path) -> ExportData:
    nights_by_date: dict[date, SleepNight] = {}
    days_by_date: dict[date, DailySummary] = {}
    activities: dict[int, Activity] = {}
    vo2max: dict[date, float] = {}
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        # ordre trié : en cas de chevauchement de périodes, le fichier le plus
        # récent (nom trié en dernier) écrase les enregistrements précédents
        for name in sorted(fnmatch.filter(names, SLEEP_GLOB)):
            for night in parse_sleep_records(json.loads(zf.read(name))):
                nights_by_date[night.calendar_date] = night
        for name in sorted(fnmatch.filter(names, UDS_GLOB)):
            for day in parse_uds_records(json.loads(zf.read(name))):
                days_by_date[day.calendar_date] = day
        for name in sorted(fnmatch.filter(names, ACTIVITIES_GLOB)):
            for act in parse_activity_records(json.loads(zf.read(name))):
                activities[act.activity_id] = act
        for name in sorted(fnmatch.filter(names, MAXMET_GLOB)):
            vo2max.update(parse_maxmet_records(json.loads(zf.read(name))))
    nights = sorted(nights_by_date.values(), key=lambda n: n.calendar_date)
    return ExportData(
        nights=nights,
        days=days_by_date,
        activities=sorted(activities.values(), key=lambda a: a.start_gmt),
        vo2max=vo2max,
    )
