"""Vues : tableaux de bord sommeil et activités, alimentés par la base SQLite."""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from garmin_sleep.activity_analysis import analyze_activities
from garmin_sleep.activity_report import build_activity_payload
from garmin_sleep.activity_tips import generate_activity_tips
from garmin_sleep.analysis import analyze
from garmin_sleep.report import build_html, build_nav, build_payload, build_tabs
from garmin_sleep.tips import generate_tips

from . import models as orm
from .converters import load_export_from_db
from .services.garmin_api import has_tokens
from .services.sync import make_fetch, run_sync


def _params(request) -> tuple[ZoneInfo, int | None]:
    """Fuseau (?tz=) et fenêtre en jours (?days=, ignorée si invalide ou < 1)."""
    try:
        tz = ZoneInfo(request.GET.get("tz", settings.TIME_ZONE))
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(settings.TIME_ZONE)
    try:
        days_limit = int(request.GET["days"])
    except (KeyError, ValueError):
        days_limit = None
    else:
        if days_limit < 1:
            days_limit = None
    return tz, days_limit


def _build(request) -> dict | None:
    """Payload du tableau de bord sommeil depuis la base ; None si aucune nuit."""
    tz, days_limit = _params(request)
    export = load_export_from_db()
    if not export.nights:
        return None
    analysis = analyze(export, tz, days_limit=days_limit)
    return build_payload(analysis, generate_tips(analysis))


def _build_activities(request) -> dict | None:
    """Payload du tableau de bord activités ; None si aucune activité."""
    tz, days_limit = _params(request)
    analysis = analyze_activities(load_export_from_db(), tz, days_limit=days_limit)
    if analysis is None:
        return None
    return build_activity_payload(analysis, generate_activity_tips(analysis))


def _nav(request) -> str:
    notice = " ".join(str(m) for m in messages.get_messages(request)) or None
    return build_nav(
        setup_url=reverse("sleep:setup"),
        sync_url=reverse("sleep:sync"),
        csrf_token=get_token(request),
        notice=notice,
        next_url=request.path,
    )


def _tabs(active: str) -> str:
    return build_tabs(
        [
            ("🌙 Sommeil", reverse("sleep:dashboard"), active == "sleep"),
            ("🏃 Activités", reverse("sleep:activities"), active == "activities"),
        ]
    )


def dashboard(request) -> HttpResponse:
    payload = _build(request)
    if payload is None:
        if orm.Activity.objects.exists():
            return redirect("sleep:activities")
        return redirect("sleep:setup")
    return HttpResponse(build_html(payload, nav=_nav(request), tabs=_tabs("sleep")))


def activities(request) -> HttpResponse:
    payload = _build_activities(request)
    if payload is None:
        return redirect("sleep:setup")
    return HttpResponse(
        build_html(
            payload, nav=_nav(request), tabs=_tabs("activities"), template_name="activities.html"
        )
    )


@require_POST
def sync(request) -> HttpResponse:
    """Rattrapage depuis les dernières données en base, puis retour à la page d'origine."""
    try:
        result = run_sync(make_fetch(settings), date.today())
    except Exception as exc:
        messages.error(request, f"Échec de la synchronisation : {exc}")
    else:
        messages.success(
            request,
            f"Synchronisé du {result.start:%d.%m} au {result.end:%d.%m} : "
            f"{result.nights} nuit(s), {result.days} journée(s), "
            f"{result.activities} activité(s).",
        )
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect("sleep:dashboard")


def setup(request) -> HttpResponse:
    """Instructions de configuration (.env.local) et état de l'application."""
    return render(
        request,
        "sleep/setup.html",
        {
            "has_credentials": bool(settings.GARMIN_EMAIL and settings.GARMIN_PASSWORD),
            "has_personal_key": bool(settings.GARMIN_PERSONAL_API_KEY),
            "has_tokens": has_tokens(settings.GARMIN_TOKENSTORE),
            "n_nights": orm.SleepNight.objects.count(),
            "n_activities": orm.Activity.objects.count(),
            "tokenstore": settings.GARMIN_TOKENSTORE,
        },
    )


def payload_json(request) -> JsonResponse:
    payload = _build(request)
    if payload is None:
        return JsonResponse({"error": "aucune donnée en base"}, status=404)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


def activities_json(request) -> JsonResponse:
    payload = _build_activities(request)
    if payload is None:
        return JsonResponse({"error": "aucune activité en base"}, status=404)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
