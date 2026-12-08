from django.urls import path

from . import views

app_name = "sleep"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("activites/", views.activities, name="activities"),
    path("setup/", views.setup, name="setup"),
    path("sync/", views.sync, name="sync"),
    path("api/payload.json", views.payload_json, name="payload"),
    path("api/activities.json", views.activities_json, name="activities_payload"),
]
