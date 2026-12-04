# garmin-sleep — recettes de développement

default:
    @just --list

# Lancer les tests
test:
    uv run pytest -q

# Appliquer les migrations (crée db.sqlite3 au premier lancement)
migrate:
    uv run python manage.py migrate

# Tableau de bord Django : http://127.0.0.1:8765/
run: migrate
    uv run python manage.py runserver 127.0.0.1:8765

# Importer un export Garmin GDPR dans la base : just import-zip /chemin/export.zip
import-zip zip: migrate
    uv run python manage.py import_zip "{{zip}}"

# Connexion interactive Garmin Connect : identifiants jamais écrits sur disque,
# seuls les jetons OAuth sont stockés dans ./.garmin_tokens (0600)
login:
    uv run python manage.py garmin_login

# Rattraper les données depuis la dernière nuit en base (ou `just sync 90` : N derniers jours)
# Prérequis : GARMIN_PERSONAL_API_KEY dans .env.local, sinon `just login` — voir /setup/
sync days="": migrate
    uv run python manage.py sync_garmin {{ if days != "" { "--days " + days } else { "" } }}
