from django.contrib import admin

from .models import Activity, DailySummary, SleepNight, Vo2Max


@admin.register(SleepNight)
class SleepNightAdmin(admin.ModelAdmin):
    list_display = ("calendar_date", "score_overall", "deep_s", "rem_s", "lowest_spo2", "source")
    list_filter = ("source",)
    date_hierarchy = "calendar_date"


@admin.register(DailySummary)
class DailySummaryAdmin(admin.ModelAdmin):
    list_display = ("calendar_date", "steps", "resting_hr", "avg_stress", "source")
    list_filter = ("source",)
    date_hierarchy = "calendar_date"


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("start_gmt", "activity_type", "name", "duration_s", "training_load", "source")
    list_filter = ("activity_type", "source")
    date_hierarchy = "start_gmt"


@admin.register(Vo2Max)
class Vo2MaxAdmin(admin.ModelAdmin):
    list_display = ("calendar_date", "value", "source")
    list_filter = ("source",)
