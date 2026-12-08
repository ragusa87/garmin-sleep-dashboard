# garmin-sleep

> This is a vibe-coded app ! Not reviewed


Tableau de bord local d'analyse du sommeil **et de l'activité physique** à partir
de vos données Garmin.
Application Django avec base **SQLite** locale ; les données arrivent soit d'un
**export GDPR (zip)**, soit directement de l'**API Garmin Connect**.
Tout se passe sur votre machine : aucune donnée n'est envoyée nulle part
(la synchronisation API parle uniquement aux serveurs Garmin).

## Démarrage rapide (Justfile)

Depuis le dossier `sleep-app`, avec [just](https://github.com/casey/just) :

```bash
just sync                            # rattrapage depuis les dernières données en base (Personal API)
just sync 90                         # … ou les 90 derniers jours
just import-zip /chemin/export.zip   # ou : charger un export GDPR dans la base
just run                             # tableau de bord : http://127.0.0.1:8765/
just test                            # suite pytest
```

### Connexion à Garmin Connect

- **Clé Personal API (recommandé)** — créer une clé sur
  [Garmin Connect](https://connect.garmin.com/app/settings/personalApiToken)
  ([FAQ](https://developer.garmin.com/gc-developer-program/personal/personal-faq/)),
  puis `GARMIN_PERSONAL_API_KEY=…` dans `.env.local` (jamais commité). La clé est
  échangée contre un jeton de 24 h mis en cache dans `./.garmin_tokens/personal/`
  (`0600`) ; ni e-mail ni mot de passe.
- **`just login`** (sans clé) — e-mail et mot de passe demandés au clavier
  (saisie masquée, MFA supporté), **jamais écrits sur disque** ; seuls les
  jetons de session OAuth sont conservés dans `./.garmin_tokens`.
- **`GARMIN_EMAIL` / `GARMIN_PASSWORD`** dans `.env.local` — fallback non
  interactif, à éviter (mot de passe en clair sur disque).

La synchronisation est **incrémentale** : sommeil et activités reprennent chacun
depuis leur dernière date en base (moins 2 jours, Garmin finalisant parfois une
nuit après coup), ou 365 jours si la base est vide. Le bouton « 🔄 Synchroniser » du tableau de bord
fait la même chose. Une valeur absente côté API (moments agités, sous-scores)
n'efface pas celle importée depuis un zip.

La page `http://127.0.0.1:8765/setup/` (lien « ⚙️ Configuration » du tableau de
bord) affiche ces instructions et l'état de la configuration ; le tableau de
bord y redirige tant que la base est vide. **Tout reste dans le dossier du
projet**, rien n'est lu ni écrit ailleurs (compatible conteneur). Les deux
sources (zip et API) peuvent être combinées librement : l'écriture est un
upsert par date (par identifiant Garmin pour les activités).

## Le tableau de bord

`http://127.0.0.1:8765/` affiche :

- des cartes de synthèse (score moyen, durée, régularité du coucher, jetlag social) ;
- des **conseils personnalisés** basés sur vos propres données, avec les chiffres qui les justifient ;
- les graphiques : stades de sommeil empilés + tendances 7/30 jours, score, heure de coucher,
  profil par jour de la semaine ;
- une section **Oxymétrie nocturne (SpO2)** : minima et moyenne par nuit avec seuils 85/80 %,
  tableau mensuel des désaturations, et alerte si la tendance se dégrade sur 30 jours
  (utile pour le suivi d'un traitement de l'apnée du sommeil — PPC ou orthèse d'avancée
  mandibulaire). Cette section n'apparaît que si la montre a mesuré la SpO2 ;
- les corrélations entre la journée (pas, intensité, stress, Body Battery, FC au repos)
  et la nuit qui suit.

## Le tableau de bord des activités

`http://127.0.0.1:8765/activites/` (onglet « 🏃 Activités », à côté de « 🌙 Sommeil ») affiche :

- des cartes de synthèse (séances et heures par semaine, minutes intensives, pas,
  ratio de charge, VO2max, renforcement, jours depuis la dernière séance) ;
- des **conseils** : minutes intensives sous l'objectif OMS, montée en charge trop
  rapide (ratio aigu/chronique > 1,5), absence de renforcement musculaire, séances
  trop rares ou concentrées sur deux jours, footings trop intenses (zone 3),
  pas quotidiens, longues coupures, baisse de charge ou de VO2max, enchaînement de
  journées dures, effet des grosses séances sur le score de sommeil ;
- les graphiques : volume hebdomadaire par sport, charge aiguë/chronique et ratio,
  minutes intensives par semaine, pas, VO2max, répartition par sport, zones de FC,
  jours et heures des séances, et la liste des dernières séances.

Sources : `summarizedActivities` et `MetricsMaxMetData` de l'export zip, ou
`activitylist-service` et `maxmet/daily` côté API.

### Options (paramètres d'URL)

| Paramètre | Effet |
|---|---|
| `?days=30` | limiter l'analyse aux N derniers jours |
| `?tz=Europe/Paris` | fuseau horaire local (défaut : Europe/Zurich) |

Valables pour les deux tableaux de bord. Le payload brut est disponible en JSON sur
`/api/payload.json` et `/api/activities.json` (mêmes paramètres),
et les données se parcourent dans l'admin Django (`/admin/`, après
`uv run python manage.py createsuperuser`).

### Variables d'environnement

Définies dans `.env.local` (chargé par les settings, l'environnement réel
garde la priorité) ou dans l'environnement :

| Variable | Effet |
|---|---|
| `GARMIN_PERSONAL_API_KEY` | clé Personal API Garmin (prioritaire pour la synchronisation) |
| `GARMIN_EMAIL` / `GARMIN_PASSWORD` | identifiants Garmin Connect (fallback non interactif ; préférer `just login`) |
| `GARMIN_TOKENSTORE` | dossier des jetons (défaut : `./.garmin_tokens`) |
| `DATABASE_NAME` | chemin du fichier SQLite (défaut : `db.sqlite3`) |
| `GARMIN_SLEEP_TZ` | fuseau horaire par défaut (défaut : `Europe/Zurich`) |

## Rafraîchir avec de nouvelles données

- **API** : `just sync` ou le bouton « 🔄 Synchroniser » — rattrapage depuis les dernières données en base.
- **Export GDPR** : demander un export sur
  <https://www.garmin.com/fr-FR/account/datamanagement/exportdata/>, télécharger
  le zip reçu par e-mail, puis `just import-zip /chemin/export.zip`
  (aucune extraction nécessaire).

## Développement

```bash
cd sleep-app
uv run pytest                     # tests
uv run python manage.py runserver # lancement direct
```

Architecture : le cœur d'analyse reste un paquet de fonctions pures
(`src/garmin_sleep` : `parser.py` → `metrics.py` → `analysis.py` → `tips.py` →
`report.py`, et en parallèle `activity_metrics.py` → `activity_analysis.py` →
`activity_tips.py` → `activity_report.py`), sans dépendance à Django. L'application Django (`config/`, `sleep/`)
l'entoure : modèles ORM (`sleep/models.py`), conversions ORM ↔ dataclasses
(`sleep/converters.py`), upsert (`sleep/services/store.py`), client API
(`sleep/services/garmin_api.py`), commandes `import_zip` / `sync_garmin`, et une
vue qui rend le tableau de bord existant. Chart.js est embarqué
(`static/chart.umd.js`) — le tableau de bord fonctionne hors ligne.
