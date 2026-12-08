"""Conseils d'activité physique : une règle = une fonction de RULES.

Repères : OMS (150–300 min d'activité modérée par semaine, une minute vigoureuse
comptant double ; renforcement musculaire au moins 2 jours par semaine) et ratio
de charge aiguë/chronique (zone favorable ≈ 0,8–1,3).
"""

from __future__ import annotations

from typing import Callable

from .activity_analysis import ActivityAnalysis
from .tips import Tip

ActivityRule = Callable[[ActivityAnalysis], "Tip | None"]


def _num(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _pct(share: float) -> str:
    return f"{share * 100:.0f} %"


def rule_low_intensity(a: ActivityAnalysis) -> Tip | None:
    if a.intensity_min_week_4w is None or a.intensity_min_week_4w >= 150:
        return None
    return Tip(
        id="low_intensity",
        priority=1,
        title="Pas assez de minutes d'activité intense",
        body=(
            "Sur les 4 dernières semaines, vous êtes sous les 150 minutes hebdomadaires "
            "recommandées par l'OMS (une minute vigoureuse compte double). C'est le levier "
            "le plus solide pour la santé cardiovasculaire et métabolique. Ajoutez par exemple "
            "deux marches rapides de 20 minutes ou une séance d'endurance par semaine."
        ),
        evidence={"Minutes intensives / semaine (4 sem.)": f"{a.intensity_min_week_4w:.0f}"},
    )


def rule_load_spike(a: ActivityAnalysis) -> Tip | None:
    spike_now = a.acwr_current is not None and a.acwr_current > 1.5
    if not spike_now and a.acwr_high_days_14d < 2:
        return None
    evidence = {"Jours au-dessus de 1,5 (14 j)": str(a.acwr_high_days_14d)}
    if a.acwr_current is not None:
        evidence["Ratio actuel"] = _num(a.acwr_current, 2)
    return Tip(
        id="load_spike",
        priority=1,
        title="Montée en charge trop rapide",
        body=(
            "Votre charge des 7 derniers jours dépasse largement votre moyenne des 4 dernières "
            "semaines (ratio aigu/chronique > 1,5). Ces pics sont associés à un risque accru de "
            "blessure et de fatigue. Après une période calme, augmentez le volume d'environ 10 % "
            "par semaine et gardez le ratio entre 0,8 et 1,3."
        ),
        evidence=evidence,
    )


def rule_no_strength(a: ActivityAnalysis) -> Tip | None:
    per_week = a.strength_sessions_8w / 8
    if per_week >= 2:
        return None
    return Tip(
        id="no_strength",
        priority=2 if a.strength_sessions_8w == 0 else 3,
        title=(
            "Ajoutez du renforcement musculaire"
            if a.strength_sessions_8w == 0
            else "Renforcement : visez deux séances par semaine"
        ),
        body=(
            "L'OMS recommande un renforcement musculaire au moins deux jours par semaine, en "
            "plus de l'endurance. Il protège les articulations et les tendons (précieux pour la "
            "course), entretient la masse musculaire et la densité osseuse. Deux séances de "
            "20 à 30 minutes suffisent : squats, fentes, gainage, pompes, tirages."
        ),
        evidence={"Séances de renforcement (8 sem.)": str(a.strength_sessions_8w)},
    )


def rule_low_frequency(a: ActivityAnalysis) -> Tip | None:
    if a.sessions_per_week_8w >= 2:
        return None
    return Tip(
        id="low_frequency",
        priority=2,
        title="Bougez plus régulièrement",
        body=(
            "Moins de deux séances par semaine en moyenne sur les 8 dernières semaines. La "
            "régularité compte plus que l'intensité : trois séances courtes valent mieux "
            "qu'une longue. Bloquez des créneaux fixes dans votre agenda."
        ),
        evidence={"Séances / semaine (8 sem.)": _num(a.sessions_per_week_8w)},
    )


def rule_easy_too_hard(a: ActivityAnalysis) -> Tip | None:
    z = a.running_zone_shares_13w
    if z is None or z[0] + z[1] >= 0.5 or z[2] < 0.3:
        return None
    return Tip(
        id="easy_too_hard",
        priority=2,
        title="Courez plus lentement la plupart du temps",
        body=(
            "Moins de la moitié de votre temps de course est en zones 1-2 et une grande part "
            "en zone 3, une intensité « moyenne » qui fatigue sans développer au mieux "
            "l'endurance. Visez environ 80 % du volume en aisance respiratoire (vous pouvez "
            "parler) et 20 % en séances vraiment dures (fractionné, seuil)."
        ),
        evidence={
            "Zones 1-2 (course, 13 sem.)": _pct(z[0] + z[1]),
            "Zone 3": _pct(z[2]),
            "Zones 4-5": _pct(z[3] + z[4]),
        },
    )


def rule_low_steps(a: ActivityAnalysis) -> Tip | None:
    if a.steps_avg_30d is None or a.steps_avg_30d >= 7000:
        return None
    return Tip(
        id="low_steps",
        priority=2,
        title="Marchez davantage au quotidien",
        body=(
            "Votre moyenne de pas est sous 7 000 par jour. Au-delà de ce seuil, les études "
            "observent une baisse nette de la mortalité, indépendamment du sport. Marche pour "
            "les trajets courts, escaliers, appels téléphoniques debout."
        ),
        evidence={"Pas / jour (30 j)": f"{a.steps_avg_30d:,.0f}".replace(",", " ")},
    )


def rule_vo2max_drop(a: ActivityAnalysis) -> Tip | None:
    if a.vo2max_latest is None or a.vo2max_prev_90d is None:
        return None
    if a.vo2max_latest - a.vo2max_prev_90d > -2:
        return None
    return Tip(
        id="vo2max_drop",
        priority=2,
        title="Votre VO2max baisse",
        body=(
            "Votre VO2max estimée a perdu au moins 2 points en 3 mois. C'est l'un des meilleurs "
            "marqueurs de santé cardiorespiratoire. Une séance hebdomadaire d'intervalles "
            "(par ex. 4 × 4 min soutenues) suffit souvent à la faire remonter."
        ),
        evidence={
            "Il y a 3 mois": f"{a.vo2max_prev_90d:.0f}",
            "Aujourd'hui": f"{a.vo2max_latest:.0f}",
        },
    )


def rule_long_gap(a: ActivityAnalysis) -> Tip | None:
    if a.longest_gap_90d is None or a.longest_gap_90d[1] < 14:
        return None
    gap_start, days = a.longest_gap_90d
    return Tip(
        id="long_gap",
        priority=3,
        title="Évitez les longues coupures",
        body=(
            "Vous avez eu une interruption d'au moins deux semaines ces 3 derniers mois. La "
            "forme se perd vite et la reprise trop brutale expose aux blessures. Pendant les "
            "périodes chargées ou les vacances, gardez une à deux séances courtes par semaine."
        ),
        evidence={"Coupure": f"{days} jours à partir du {gap_start:%d.%m.%Y}"},
    )


def rule_detraining(a: ActivityAnalysis) -> Tip | None:
    if a.acwr_low_days_28d < 21:
        return None
    return Tip(
        id="detraining",
        priority=3,
        title="Votre charge d'entraînement diminue",
        body=(
            "Depuis plusieurs semaines, votre charge récente reste sous 80 % de votre moyenne "
            "habituelle. C'est utile pour récupérer, mais prolongé, cela fait baisser la forme. "
            "Si ce n'est pas voulu, réintroduisez progressivement une séance de plus par semaine."
        ),
        evidence={"Jours avec ratio < 0,8 (28 j)": str(a.acwr_low_days_28d)},
    )


def rule_clustered_days(a: ActivityAnalysis) -> Tip | None:
    if a.n_sessions_13w < 12 or a.top2_weekday_share is None or a.top2_weekday_share < 0.6:
        return None
    return Tip(
        id="clustered_days",
        priority=3,
        title="Répartissez vos séances dans la semaine",
        body=(
            "La majorité de vos séances tombe sur deux jours de la semaine. Mieux réparties, "
            "elles laissent le temps de récupérer et entretiennent un stimulus régulier : "
            "placez par exemple le renforcement ou le yoga sur les jours vides."
        ),
        evidence={"Part des 2 jours les plus chargés (13 sem.)": _pct(a.top2_weekday_share)},
    )


def rule_back_to_back_hard(a: ActivityAnalysis) -> Tip | None:
    if a.back_to_back_hard_60d < 3:
        return None
    return Tip(
        id="back_to_back_hard",
        priority=3,
        title="Alternez jours durs et jours faciles",
        body=(
            "Plusieurs fois ces deux derniers mois, deux journées très chargées se sont "
            "enchaînées. Le progrès se construit pendant la récupération : faites suivre une "
            "grosse séance d'un jour de repos, de yoga ou d'endurance très légère."
        ),
        evidence={"Enchaînements (60 j)": str(a.back_to_back_hard_60d)},
    )


def rule_sleep_after_hard(a: ActivityAnalysis) -> Tip | None:
    s = a.sleep_after_load
    if s.n_hard < 14 or s.n_rest < 14 or s.hard_score is None or s.rest_score is None:
        return None
    if s.rest_score - s.hard_score < 3:
        return None
    return Tip(
        id="sleep_after_hard",
        priority=3,
        title="Vos grosses séances pèsent sur votre sommeil",
        body=(
            "Votre score de sommeil est plus bas les nuits qui suivent une journée très "
            "chargée. Planifiez ces séances plutôt en journée qu'en soirée, hydratez-vous, "
            "et prévoyez une soirée calme et un coucher régulier ces jours-là."
        ),
        evidence={
            "Score après grosse séance": f"{s.hard_score:.0f} (n={s.n_hard})",
            "Score après jour de repos": f"{s.rest_score:.0f} (n={s.n_rest})",
        },
    )


def rule_vo2max_up(a: ActivityAnalysis) -> Tip | None:
    if a.vo2max_latest is None or a.vo2max_prev_90d is None:
        return None
    if a.vo2max_latest - a.vo2max_prev_90d < 2:
        return None
    return Tip(
        id="vo2max_up",
        priority=4,
        title="Votre VO2max progresse 👏",
        body=(
            "Votre VO2max estimée a gagné au moins 2 points en 3 mois : votre entraînement "
            "porte ses fruits. Conservez la régularité et la progressivité."
        ),
        evidence={
            "Il y a 3 mois": f"{a.vo2max_prev_90d:.0f}",
            "Aujourd'hui": f"{a.vo2max_latest:.0f}",
        },
    )


RULES: tuple[ActivityRule, ...] = (
    rule_low_intensity,
    rule_load_spike,
    rule_no_strength,
    rule_low_frequency,
    rule_easy_too_hard,
    rule_low_steps,
    rule_vo2max_drop,
    rule_long_gap,
    rule_detraining,
    rule_clustered_days,
    rule_back_to_back_hard,
    rule_sleep_after_hard,
    rule_vo2max_up,
)


def generate_activity_tips(analysis: ActivityAnalysis) -> list[Tip]:
    tips = [tip for rule in RULES if (tip := rule(analysis)) is not None]
    return sorted(tips, key=lambda t: t.priority)
