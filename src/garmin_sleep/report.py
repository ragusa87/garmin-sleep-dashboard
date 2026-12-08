"""Transformation de l'Analysis en payload JSON + rendu HTML autonome."""

from __future__ import annotations

import html as html_mod
import json
from importlib import resources

from .analysis import Analysis
from .tips import Tip

WEEKDAYS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]

CORR_LABELS_FR = {
    "steps": "Pas (veille)",
    "intensity_min": "Minutes intensives (veille)",
    "avg_stress": "Stress moyen (veille)",
    "bb_charged": "Body Battery rechargée (veille)",
    "resting_hr": "FC au repos (veille)",
}


def _offset_to_clock(offset_min: float | None) -> str | None:
    if offset_min is None:
        return None
    total = (offset_min + 18 * 60) % 1440
    return f"{int(total // 60):02d}:{int(total % 60):02d}"


def build_payload(analysis: Analysis, tips: list[Tip]) -> dict:
    nights_payload = []
    by_date = {n.calendar_date: n for n in analysis.nights}
    for row in analysis.night_rows:
        n = by_date[row.calendar_date]
        nights_payload.append(
            {
                "date": row.calendar_date.isoformat(),
                "total_h": round(row.total_h, 2),
                "deep_h": round(n.deep_s / 3600, 2),
                "light_h": round(n.light_s / 3600, 2),
                "rem_h": round((n.rem_s or 0) / 3600, 2),
                "awake_h": round(n.awake_s / 3600, 2),
                "score": n.scores.overall if n.scores else None,
                "bedtime_offset_min": round(
                    (row.bedtime_local.hour * 60 + row.bedtime_local.minute - 18 * 60) % 1440, 1
                ),
                "bedtime_clock": row.bedtime_local.strftime("%H:%M"),
                "efficiency": round(row.efficiency * 100, 1) if row.efficiency else None,
                "spo2_avg": round(n.avg_spo2, 1) if n.avg_spo2 is not None else None,
                "spo2_low": n.lowest_spo2,
            }
        )

    return {
        "tz": analysis.tz_name,
        "period": {
            "start": analysis.nights[0].calendar_date.isoformat() if analysis.nights else None,
            "end": analysis.nights[-1].calendar_date.isoformat() if analysis.nights else None,
            "n_nights": len(analysis.nights),
        },
        "summary": {
            "avg_score": round(analysis.avg_score, 1) if analysis.avg_score is not None else None,
            "avg_total_h_30d": (
                round(analysis.avg_total_h_30d, 2)
                if analysis.avg_total_h_30d is not None
                else None
            ),
            "median_bedtime": _offset_to_clock(analysis.median_bedtime_offset_min),
            "bedtime_std_min": (
                round(analysis.bedtime_std_min) if analysis.bedtime_std_min is not None else None
            ),
            "social_jetlag_min": (
                round(analysis.social_jetlag_min)
                if analysis.social_jetlag_min is not None
                else None
            ),
            "avg_deep_pct": (
                round(analysis.avg_deep_pct, 1) if analysis.avg_deep_pct is not None else None
            ),
            "avg_rem_pct": (
                round(analysis.avg_rem_pct, 1) if analysis.avg_rem_pct is not None else None
            ),
            "avg_spo2": round(analysis.avg_spo2, 1) if analysis.avg_spo2 is not None else None,
            "low_spo2_share": (
                round(analysis.low_spo2_night_share * 100)
                if analysis.low_spo2_night_share is not None
                else None
            ),
        },
        "spo2": {
            "monthly": [
                {
                    "month": m.month,
                    "n": m.n,
                    "avg": round(m.avg_spo2, 1) if m.avg_spo2 is not None else None,
                    "median_low": m.median_lowest,
                    "below_85": (
                        round(m.share_below_85 * 100) if m.share_below_85 is not None else None
                    ),
                    "below_80": (
                        round(m.share_below_80 * 100) if m.share_below_80 is not None else None
                    ),
                }
                for m in analysis.monthly_spo2
            ],
            "recent_low_share": (
                round(analysis.spo2_low_share_recent * 100)
                if analysis.spo2_low_share_recent is not None
                else None
            ),
            "prev_low_share": (
                round(analysis.spo2_low_share_prev * 100)
                if analysis.spo2_low_share_prev is not None
                else None
            ),
        },
        "nights": nights_payload,
        "trends": {
            "total_h_7d": [[d.isoformat(), round(v, 2)] for d, v in analysis.trend_total_h_7d],
            "total_h_30d": [[d.isoformat(), round(v, 2)] for d, v in analysis.trend_total_h_30d],
            "score_7d": [[d.isoformat(), round(v, 1)] for d, v in analysis.trend_score_7d],
            "score_30d": [[d.isoformat(), round(v, 1)] for d, v in analysis.trend_score_30d],
        },
        "weekday": [
            {
                "label": WEEKDAYS_FR[w.weekday],
                "n": w.n,
                "avg_total_h": round(w.avg_total_h, 2),
                "avg_score": round(w.avg_score, 1) if w.avg_score is not None else None,
                "avg_bedtime": _offset_to_clock(w.avg_bedtime_offset_min),
            }
            for w in analysis.weekday
        ],
        "correlations": [
            {
                "label": CORR_LABELS_FR.get(c.variable, c.variable),
                "target": "Durée" if c.target == "total_h" else "Score",
                "r": round(c.r, 3) if c.r is not None else None,
                "n": c.n,
            }
            for c in analysis.correlations
        ],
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


def build_nav(
    setup_url: str | None = None,
    sync_url: str | None = None,
    csrf_token: str = "",
    notice: str | None = None,
    links: list[tuple[str, str]] | None = None,
    next_url: str | None = None,
) -> str:
    """Barre d'actions du mode Django (liens entre tableaux de bord, configuration, synchro)."""
    esc = html_mod.escape
    parts = [f'<a href="{esc(url)}">{esc(label)}</a>' for label, url in links or []]
    if sync_url:
        next_input = (
            f'<input type="hidden" name="next" value="{esc(next_url)}">' if next_url else ""
        )
        parts.append(
            f'<form method="post" action="{esc(sync_url)}">'
            f'<input type="hidden" name="csrfmiddlewaretoken" value="{esc(csrf_token)}">'
            f"{next_input}"
            '<button type="submit">🔄 Synchroniser</button></form>'
        )
    if setup_url:
        parts.append(f'<a href="{esc(setup_url)}">⚙️ Configuration</a>')
    if notice:
        parts.append(f'<span class="notice">{esc(notice)}</span>')
    return f'<nav class="setup-link">{"".join(parts)}</nav>' if parts else ""


def build_tabs(tabs: list[tuple[str, str, bool]]) -> str:
    """Onglets entre tableaux de bord : (libellé, url, actif)."""
    esc = html_mod.escape
    items = "".join(
        f'<a href="{esc(url)}" class="tab active" aria-current="page">{esc(label)}</a>'
        if active
        else f'<a href="{esc(url)}" class="tab">{esc(label)}</a>'
        for label, url, active in tabs
    )
    return f'<nav class="tabs">{items}</nav>' if items else ""


def build_html(
    payload: dict,
    setup_url: str | None = None,
    nav: str | None = None,
    template_name: str = "dashboard.html",
    tabs: str = "",
) -> str:
    """HTML autonome ; setup_url ou nav (voir build_nav) ajoutent la barre du mode Django."""
    pkg = resources.files("garmin_sleep")
    template = (pkg / "templates" / template_name).read_text(encoding="utf-8")
    chartjs = (pkg / "static" / "chart.umd.js").read_text(encoding="utf-8")
    if nav is None:
        nav = build_nav(setup_url=setup_url)
    # </script> dans les chaînes JSON casserait le tag <script> englobant
    payload_js = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return (
        template.replace("/*{{CHARTJS}}*/", chartjs)
        .replace('"{{PAYLOAD}}"', payload_js)
        .replace("<!--{{NAV}}-->", nav)
        .replace("<!--{{TABS}}-->", tabs)
    )
