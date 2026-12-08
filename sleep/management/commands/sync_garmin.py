"""manage.py sync_garmin — rattrape les données manquantes depuis Garmin Connect."""

from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...services.sync import make_fetch, run_sync


class Command(BaseCommand):
    help = (
        "Synchronise nuits, journées, activités et VO2max depuis Garmin Connect : "
        "Personal API si GARMIN_PERSONAL_API_KEY est défini, sinon session `just login`. "
        "Par défaut, chaque flux reprend depuis sa dernière date en base (ou 365 jours)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days", type=int, default=None, metavar="N",
            help="fenêtre fixe : N derniers jours au lieu du rattrapage automatique",
        )

    def handle(self, *args, **options):
        days = options["days"]
        if days is not None and days < 1:
            raise CommandError("--days doit être ≥ 1")
        try:
            fetch = make_fetch(settings)
        except Exception as exc:
            raise CommandError(f"connexion Garmin impossible : {exc}") from exc
        try:
            result = run_sync(fetch, date.today(), days)
        except Exception as exc:
            raise CommandError(f"échec de la récupération : {exc}") from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Du {result.start} au {result.end} : {result.nights} nuit(s), "
                f"{result.days} journée(s), {result.activities} activité(s) et "
                f"{result.vo2max} mesure(s) de VO2max synchronisées."
            )
        )
