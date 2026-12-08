"""Personal API : mappers purs et client avec HTTP simulé (aucun réseau)."""

import base64
import json
import stat
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from sleep.services.garmin_api import api_sleep_to_night
from sleep.services.garmin_api import MAXMET_PATH
from sleep.services.personal_api import (
    ACTIVITIES_PATH,
    DAILY_SUMMARIES_PATH,
    SLEEP_RANGE_PATH,
    TOKEN_PATH,
    PersonalApiClient,
    PersonalApiError,
    date_chunks,
    fetch_activities,
    fetch_range,
    personal_summary_to_day,
)
from test_garmin_api import api_activity_item, api_maxmet_items, api_sleep_payload

NOW = 1_800_000_000.0


def make_jwt(exp: float) -> str:
    claims = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"header.{claims}.signature"


def summary_item(cal="2026-11-28", **overrides) -> dict:
    item = {
        "calendarDate": cal,
        "movement": {"steps": {"goal": 12650, "value": 14979}},
        "heartRate": {"minValue": 47, "maxValue": 126, "restingValue": 53},
        "intensityMinutes": {"goal": 150, "moderate": 48, "vigorous": 6},
        "stress": {"avgLevel": 30, "maxLevel": 99},
        "bodyBattery": {"chargedValue": 50, "drainedValue": 38},
    }
    item.update(overrides)
    return item


class FakeHttp:
    def __init__(self, routes: dict, token_exp: float = NOW + 86400):
        self.routes = routes
        self.token = make_jwt(token_exp)
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, method, url, headers):
        self.calls.append((method, url, headers))
        parsed = urlparse(url)
        if parsed.path == TOKEN_PATH:
            return 200, self.token.encode()
        handler = self.routes.get(parsed.path) or next(
            (h for prefix, h in self.routes.items() if parsed.path.startswith(prefix + "/")), None
        )
        if handler is None:
            return 404, b"{}"
        status, body = handler({k: v[0] for k, v in parse_qs(parsed.query).items()})
        return status, json.dumps(body).encode()

    def token_calls(self):
        return [c for c in self.calls if urlparse(c[1]).path == TOKEN_PATH]


def make_client(tmp_path, http, api_key="secret-key"):
    return PersonalApiClient(api_key, tmp_path / "tok" / "token.json", http=http, clock=lambda: NOW)


def test_flat_sleep_dto_maps_like_wrapped_one():
    flat = api_sleep_payload()["dailySleepDTO"]
    night = api_sleep_to_night(flat)
    assert night.calendar_date == date(2026, 7, 18)
    assert night.start_gmt == datetime(2026, 7, 17, 21, 30, tzinfo=timezone.utc)
    assert night.scores.overall == 78


def test_personal_summary_to_day_maps_nested_fields():
    day = personal_summary_to_day(summary_item())
    assert day.calendar_date == date(2026, 11, 28)
    assert day.resting_hr == 53
    assert day.steps == 14979
    assert (day.moderate_min, day.vigorous_min) == (48, 6)
    assert day.avg_stress == 30
    assert (day.bb_charged, day.bb_drained) == (50, 38)


def test_personal_summary_resting_hr_zero_is_none_and_missing_blocks_tolerated():
    day = personal_summary_to_day({"calendarDate": "2026-11-28", "heartRate": {"restingValue": 0}})
    assert day.resting_hr is None
    assert day.steps is None
    assert personal_summary_to_day({}) is None


def test_date_chunks_cover_range_without_overlap():
    chunks = date_chunks(date(2026, 1, 1), date(2026, 3, 1), 30)
    assert chunks[0] == (date(2026, 1, 1), date(2026, 1, 30))
    assert chunks[-1][1] == date(2026, 3, 1)
    for (_, prev_end), (next_start, _) in zip(chunks, chunks[1:]):
        assert (next_start - prev_end).days == 1
    assert date_chunks(date(2026, 1, 2), date(2026, 1, 1), 30) == []


def test_token_exchanged_once_and_cached_0600(tmp_path):
    http = FakeHttp({SLEEP_RANGE_PATH: lambda q: (200, [])})
    client = make_client(tmp_path, http)
    client.get(SLEEP_RANGE_PATH)
    client.get(SLEEP_RANGE_PATH)
    assert len(http.token_calls()) == 1
    method, _, headers = http.token_calls()[0]
    assert method == "POST" and headers["Authorization"] == "ApiKey secret-key"
    assert http.calls[-1][2]["Authorization"] == f"Bearer {http.token}"

    cache = tmp_path / "tok" / "token.json"
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    assert "secret-key" not in cache.read_text()

    second = make_client(tmp_path, http)
    second.get(SLEEP_RANGE_PATH)
    assert len(http.token_calls()) == 1


def test_cached_token_close_to_expiry_or_other_key_is_renewed(tmp_path):
    http = FakeHttp({SLEEP_RANGE_PATH: lambda q: (200, [])}, token_exp=NOW + 600)
    make_client(tmp_path, http).get(SLEEP_RANGE_PATH)
    make_client(tmp_path, http).get(SLEEP_RANGE_PATH)
    assert len(http.token_calls()) == 2

    http.token = make_jwt(NOW + 86400)
    make_client(tmp_path, http, api_key="other-key").get(SLEEP_RANGE_PATH)
    assert len(http.token_calls()) == 3


def test_rejected_key_raises_clear_error(tmp_path):
    def http(method, url, headers):
        return 401, b""

    with pytest.raises(PersonalApiError, match="clé invalide ou expirée"):
        make_client(tmp_path, http).token()
    with pytest.raises(PersonalApiError):
        PersonalApiClient("", tmp_path / "t.json")


def test_401_on_data_call_drops_cached_token(tmp_path):
    http = FakeHttp({SLEEP_RANGE_PATH: lambda q: (401, {})})
    client = make_client(tmp_path, http)
    with pytest.raises(PersonalApiError, match="HTTP 401"):
        client.get(SLEEP_RANGE_PATH)
    assert not (tmp_path / "tok" / "token.json").exists()


def test_fetch_range_chunks_sleep_and_maps_everything(tmp_path):
    sleep_queries = []

    def sleep_route(q):
        sleep_queries.append(q)
        if q["startDate"] == "2026-10-01":
            return 200, [api_sleep_payload()["dailySleepDTO"], {"calendarDate": "2026-10-02"}]
        return 200, []

    http = FakeHttp(
        {
            SLEEP_RANGE_PATH: sleep_route,
            DAILY_SUMMARIES_PATH: lambda q: (200, {"data": [summary_item(), {}]}),
        }
    )
    nights, days = fetch_range(make_client(tmp_path, http), date(2026, 10, 1), date(2026, 12, 3))
    assert [q["startDate"] for q in sleep_queries] == ["2026-10-01", "2026-10-31", "2026-11-30"]
    assert len(nights) == 1 and nights[0].calendar_date == date(2026, 7, 18)
    assert len(days) == 1 and days[0].resting_hr == 53


def test_fetch_activities_paginates_and_reads_vo2max(tmp_path, monkeypatch):
    monkeypatch.setattr("sleep.services.personal_api.ACTIVITIES_PAGE", 2)
    pages = {0: [api_activity_item(1), api_activity_item(2)], 2: [api_activity_item(3)]}
    activity_queries = []

    def activities_route(q):
        activity_queries.append(q)
        return 200, pages.get(int(q["start"]), [])

    maxmet_paths = []
    http = FakeHttp({ACTIVITIES_PATH: activities_route, MAXMET_PATH: lambda q: (200, api_maxmet_items())})
    real_call = http.__call__

    def recording(method, url, headers):
        if MAXMET_PATH in url:
            maxmet_paths.append(urlparse(url).path)
        return real_call(method, url, headers)

    client = make_client(tmp_path, recording)
    activities, vo2max = fetch_activities(client, date(2026, 11, 1), date(2026, 12, 5))
    assert [a.activity_id for a in activities] == [1, 2, 3]
    assert [q["start"] for q in activity_queries] == ["0", "2"]
    assert activity_queries[0]["startDate"] == "2026-11-01"
    assert maxmet_paths == [f"{MAXMET_PATH}/2026-11-01/2026-12-05"]
    assert vo2max == {date(2026, 12, 1): 46.0}
