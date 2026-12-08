"""Modèles ORM — miroir persistant des dataclasses de garmin_sleep.models.

La logique d'analyse reste dans garmin_sleep (fonctions pures) ; ces modèles ne
font que stocker. Les conversions ORM <-> dataclasses vivent dans converters.py.
"""

from django.db import models


class Source(models.TextChoices):
    ZIP = "zip", "Export GDPR (zip)"
    API = "api", "API Garmin Connect"


class SleepNight(models.Model):
    calendar_date = models.DateField(unique=True)  # date du matin (réveil)
    start_gmt = models.DateTimeField()
    end_gmt = models.DateTimeField()
    deep_s = models.IntegerField(default=0)
    light_s = models.IntegerField(default=0)
    rem_s = models.IntegerField(null=True, blank=True)
    awake_s = models.IntegerField(default=0)
    unmeasurable_s = models.IntegerField(default=0)
    awake_count = models.IntegerField(null=True, blank=True)
    avg_sleep_stress = models.FloatField(null=True, blank=True)
    restless_moments = models.IntegerField(null=True, blank=True)
    avg_spo2 = models.FloatField(null=True, blank=True)
    lowest_spo2 = models.IntegerField(null=True, blank=True)
    avg_sleep_hr = models.FloatField(null=True, blank=True)

    score_overall = models.IntegerField(null=True, blank=True)
    score_quality = models.IntegerField(null=True, blank=True)
    score_duration = models.IntegerField(null=True, blank=True)
    score_recovery = models.IntegerField(null=True, blank=True)
    score_deep = models.IntegerField(null=True, blank=True)
    score_rem = models.IntegerField(null=True, blank=True)
    score_feedback = models.TextField(null=True, blank=True)
    score_insight = models.TextField(null=True, blank=True)

    source = models.CharField(max_length=8, choices=Source.choices)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["calendar_date"]
        verbose_name = "nuit"
        verbose_name_plural = "nuits"

    def __str__(self) -> str:
        return f"Nuit du {self.calendar_date}"


class DailySummary(models.Model):
    calendar_date = models.DateField(unique=True)
    resting_hr = models.IntegerField(null=True, blank=True)
    steps = models.IntegerField(null=True, blank=True)
    moderate_min = models.IntegerField(null=True, blank=True)
    vigorous_min = models.IntegerField(null=True, blank=True)
    avg_stress = models.IntegerField(null=True, blank=True)
    bb_charged = models.IntegerField(null=True, blank=True)
    bb_drained = models.IntegerField(null=True, blank=True)

    source = models.CharField(max_length=8, choices=Source.choices)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["calendar_date"]
        verbose_name = "journée"
        verbose_name_plural = "journées"

    def __str__(self) -> str:
        return f"Journée du {self.calendar_date}"


class Activity(models.Model):
    activity_id = models.BigIntegerField(unique=True)
    start_gmt = models.DateTimeField()
    activity_type = models.CharField(max_length=64)
    duration_s = models.FloatField(default=0)
    name = models.CharField(max_length=255, null=True, blank=True)
    distance_m = models.FloatField(null=True, blank=True)
    avg_hr = models.FloatField(null=True, blank=True)
    max_hr = models.FloatField(null=True, blank=True)
    aerobic_te = models.FloatField(null=True, blank=True)
    anaerobic_te = models.FloatField(null=True, blank=True)
    training_load = models.FloatField(null=True, blank=True)
    te_label = models.CharField(max_length=64, null=True, blank=True)
    hr_zone1_s = models.FloatField(null=True, blank=True)
    hr_zone2_s = models.FloatField(null=True, blank=True)
    hr_zone3_s = models.FloatField(null=True, blank=True)
    hr_zone4_s = models.FloatField(null=True, blank=True)
    hr_zone5_s = models.FloatField(null=True, blank=True)
    moderate_min = models.IntegerField(null=True, blank=True)
    vigorous_min = models.IntegerField(null=True, blank=True)

    source = models.CharField(max_length=8, choices=Source.choices)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_gmt"]
        verbose_name = "activité"
        verbose_name_plural = "activités"

    def __str__(self) -> str:
        return f"{self.activity_type} du {self.start_gmt:%Y-%m-%d}"


class Vo2Max(models.Model):
    calendar_date = models.DateField(unique=True)
    value = models.FloatField()

    source = models.CharField(max_length=8, choices=Source.choices)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["calendar_date"]
        verbose_name = "VO2max"
        verbose_name_plural = "VO2max"

    def __str__(self) -> str:
        return f"VO2max du {self.calendar_date} : {self.value}"
