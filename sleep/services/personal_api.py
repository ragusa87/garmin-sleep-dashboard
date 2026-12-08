"""Garmin Connect Personal API (clé personnelle GARMIN_PERSONAL_API_KEY).

La clé s'échange contre un jeton Bearer (JWT, 24 h, sans refresh) mis en cache
en 0600 dans le dossier du projet. Les mappers sont purs ; le réseau passe par
un callable `http` injectable, ce qui rend le client testable hors ligne.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

from garmin_sleep.models import Activity, DailySummary, SleepNight

from .garmin_api import (
    MAXMET_PATH,
    api_activity_to_activity,
    api_maxmet_to_vo2max,
    api_sleep_to_night,
)

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
SLEEP_RANGE_PATH = "/sleep-service/sleep/dailySleepSummariesByDate"
DAILY_SUMMARIES_PATH = "/usersummary-service/v2/dailysummaries"
ACTIVITIES_PATH = "/activitylist-service/activities/search/activities"
ACTIVITIES_PAGE = 100
MAXMET_CHUNK_DAYS = 365
SLEEP_CHUNK_DAYS = 30  # l'API refuse (400) au-delà d'environ 32 jours
DAILY_CHUNK_DAYS = 365
REFRESH_MARGIN_S = 3600

Http = Callable[[str, str, dict], tuple[int, bytes]]


class PersonalApiError(RuntimeError):
    pass


def urllib_http(method: str, url: str, headers: dict) -> tuple[int, bytes]:
    request = urllib.request.Request(url, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def jwt_expiration(token: str) -> float:
    """Claim `exp` du JWT, sans vérifier la signature."""
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return float(claims["exp"])
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise PersonalApiError("le jeton reçu n'est pas un JWT valide") from exc


def _fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


def read_cached_token(path: Path, api_key: str, now: float) -> str | None:
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(cache, dict) or cache.get("fingerprint") != _fingerprint(api_key):
        return None
    try:
        if float(cache["expires_at"]) - now <= REFRESH_MARGIN_S:
            return None
        return str(cache["access_token"])
    except (KeyError, TypeError, ValueError):
        return None


def write_cached_token(path: Path, api_key: str, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "fingerprint": _fingerprint(api_key),
                "access_token": token,
                "expires_at": jwt_expiration(token),
            },
            fh,
        )
    path.chmod(0o600)


class PersonalApiClient:
    def __init__(
        self,
        api_key: str,
        token_cache: Path | str,
        http: Http = urllib_http,
        clock: Callable[[], float] = time.time,
        base_url: str = BASE_URL,
    ):
        if not api_key:
            raise PersonalApiError("GARMIN_PERSONAL_API_KEY est vide")
        self._api_key = api_key
        self._cache = Path(token_cache)
        self._http = http
        self._clock = clock
        self._base = base_url.rstrip("/")
        self._token: str | None = None

    def token(self) -> str:
        if self._token is None:
            self._token = read_cached_token(self._cache, self._api_key, self._clock())
        if self._token is None:
            status, body = self._http(
                "POST",
                self._base + TOKEN_PATH,
                {"Accept": "*/*", "Authorization": f"ApiKey {self._api_key}"},
            )
            if status != 200:
                raise PersonalApiError(
                    f"échange de la clé refusé (HTTP {status}) : clé invalide ou expirée ?"
                )
            self._token = body.decode().strip()
            write_cached_token(self._cache, self._api_key, self._token)
        return self._token

    def get(self, path: str, params: dict | None = None):
        url = self._base + path + (f"?{urlencode(params)}" if params else "")
        status, body = self._http(
            "GET",
            url,
            {"Accept": "application/json", "Authorization": f"Bearer {self.token()}"},
        )
        if status == 401:
            self._token = None
            self._cache.unlink(missing_ok=True)
        if status != 200:
            raise PersonalApiError(f"GET {path} : HTTP {status}")
        return json.loads(body) if body else None


def date_chunks(start: date, end: date, size: int) -> list[tuple[date, date]]:
    """Découpe [start, end] (bornes incluses) en tranches d'au plus `size` jours."""
    chunks = []
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=size - 1), end)
        chunks.append((current, chunk_end))
        current = chunk_end + timedelta(days=1)
    return chunks


def personal_summary_to_day(item: dict) -> DailySummary | None:
    """Entrée de /usersummary-service/v2/dailysummaries -> DailySummary."""
    item = item or {}
    cal = item.get("calendarDate")
    if not cal:
        return None
    heart = item.get("heartRate") or {}
    steps = (item.get("movement") or {}).get("steps") or {}
    intensity = item.get("intensityMinutes") or {}
    stress = item.get("stress") or {}
    battery = item.get("bodyBattery") or {}
    return DailySummary(
        calendar_date=date.fromisoformat(cal),
        resting_hr=heart.get("restingValue") or None,  # 0 = montre non portée
        steps=steps.get("value"),
        moderate_min=intensity.get("moderate"),
        vigorous_min=intensity.get("vigorous"),
        avg_stress=stress.get("avgLevel"),
        bb_charged=battery.get("chargedValue"),
        bb_drained=battery.get("drainedValue"),
    )


def fetch_range(
    client: PersonalApiClient, start: date, end: date
) -> tuple[list[SleepNight], list[DailySummary]]:
    nights: list[SleepNight] = []
    for chunk_start, chunk_end in date_chunks(start, end, SLEEP_CHUNK_DAYS):
        payload = client.get(
            SLEEP_RANGE_PATH,
            {"startDate": chunk_start.isoformat(), "endDate": chunk_end.isoformat()},
        )
        nights.extend(n for n in map(api_sleep_to_night, payload or []) if n)

    days: list[DailySummary] = []
    for chunk_start, chunk_end in date_chunks(start, end, DAILY_CHUNK_DAYS):
        payload = client.get(
            DAILY_SUMMARIES_PATH,
            {"startDate": chunk_start.isoformat(), "endDate": chunk_end.isoformat()},
        )
        items = (payload or {}).get("data") or []
        days.extend(d for d in map(personal_summary_to_day, items) if d)
    return nights, days


def fetch_activities(
    client: PersonalApiClient, start: date, end: date
) -> tuple[list[Activity], dict[date, float]]:
    activities: list[Activity] = []
    offset = 0
    while True:
        page = client.get(
            ACTIVITIES_PATH,
            {
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
                "start": offset,
                "limit": ACTIVITIES_PAGE,
            },
        ) or []
        activities.extend(a for a in map(api_activity_to_activity, page) if a)
        if len(page) < ACTIVITIES_PAGE:
            break
        offset += ACTIVITIES_PAGE

    vo2max: dict[date, float] = {}
    for chunk_start, chunk_end in date_chunks(start, end, MAXMET_CHUNK_DAYS):
        vo2max.update(
            api_maxmet_to_vo2max(
                client.get(f"{MAXMET_PATH}/{chunk_start.isoformat()}/{chunk_end.isoformat()}")
            )
        )
    return activities, vo2max
