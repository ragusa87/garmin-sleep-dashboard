from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from sleep import models as orm

from conftest import sleep_record, uds_record, zip_activity


@pytest.mark.django_db
def test_import_zip_loads_sleep_activities_and_vo2max(make_export_zip):
    zip_path = make_export_zip(
        sleep_files=[sleep_record("2026-01-02", "2026-01-01T22:00:00.0", "2026-01-02T06:00:00.0")],
        uds_files=[uds_record("2026-01-02")],
        activities=[zip_activity(1, 1796321482000), zip_activity(2, 1796000000000)],
        maxmet=[{"calendarDate": "2026-12-01", "sport": "RUNNING", "vo2MaxValue": 46.0}],
    )
    out = StringIO()
    call_command("import_zip", str(zip_path), stdout=out)
    assert "2 activité(s)" in out.getvalue()
    assert orm.Activity.objects.filter(source="zip").count() == 2
    assert orm.Vo2Max.objects.get().value == 46.0
    assert orm.SleepNight.objects.count() == 1

    call_command("import_zip", str(zip_path), stdout=StringIO())
    assert orm.Activity.objects.count() == 2


@pytest.mark.django_db
def test_import_zip_accepts_activities_only(make_export_zip):
    zip_path = make_export_zip(activities=[zip_activity(1, 1796321482000)])
    call_command("import_zip", str(zip_path), stdout=StringIO())
    assert orm.Activity.objects.count() == 1


@pytest.mark.django_db
def test_import_zip_rejects_empty_export(make_export_zip):
    with pytest.raises(CommandError, match="Aucune donnée"):
        call_command("import_zip", str(make_export_zip()), stdout=StringIO())
