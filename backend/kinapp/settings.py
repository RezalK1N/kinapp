"""Réglages Django de Kinapp.

Tout se configure par variables d'environnement (voir `.env.example` à la racine).
Sans aucune variable, l'appli démarre en mode dev : SQLite, DEBUG, comptes fictifs.
"""
import sys
from decimal import Decimal
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

# Les tests n'utilisent jamais le .env local (sinon ils tenteraient de joindre niki).
TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"

env = environ.Env()
if not TESTING:
    # parse_comments : « LDAP_BIND_DN=   # vide » doit donner une valeur vide.
    environ.Env.read_env(BASE_DIR.parent / ".env", overwrite=False, parse_comments=True)

DEBUG = env.bool("DJANGO_DEBUG", default=True)
SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-uniquement-a-changer-en-prod")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
# En prod, sans DJANGO_CSRF_TRUSTED_ORIGINS : https://<chaque nom de ALLOWED_HOSTS>.


def default_csrf_origins(debug: bool, hosts: list[str]) -> list[str]:
    return ["http://localhost:4677"] if debug else [f"https://{h}" for h in hosts if h and h[0] not in ".*"]


# Variable absente ou vide = valeur par défaut.
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[]) or default_csrf_origins(DEBUG, ALLOWED_HOSTS)

if not DEBUG and SECRET_KEY.startswith("dev-"):
    raise RuntimeError("DJANGO_SECRET_KEY doit être défini en production.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "accounts",
    "content",
    "portal",
    "kfet",
    "machines",
    "recharge",
    "ecole",
    "notifs",
    "photos",
    "fams",
    "drive",
    "caisse",
    "votes",
    "surveys",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "kinapp.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "kinapp.wsgi.application"

DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
# BDD de niki, en lecture seule (NIKI_METHOD=db). Idéalement un utilisateur SQL avec
# uniquement SELECT sur la table des comptes.
if env("NIKI_DATABASE_URL", default=""):
    DATABASES["niki"] = env.db("NIKI_DATABASE_URL")
    if DATABASES["niki"]["ENGINE"] == "django.db.backends.postgresql":
        DATABASES["niki"]["ENGINE"] = "kinapp.niki_backend"  # niki est en PostgreSQL 13
DATABASE_ROUTERS = ["kinapp.dbrouter.NikiRouter"]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(env("STATIC_ROOT", default=str(BASE_DIR / "staticfiles")))
# Fichiers de l'admin servis par whitenoise, compressés au collectstatic (image Docker).
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", default=str(BASE_DIR / "media")))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Cache mémoire par processus. Assez d'entrées pour l'EDT Lise de chaque PG (une par
# identifiant, voir ecole/lise.py) en plus de l'annuaire, des stats Kfet, etc.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                      "OPTIONS": {"MAX_ENTRIES": 4677}},
          # Compteurs partagés entre les processus gunicorn (limites de connexion et de
          # photos) : table créée par « manage.py createcachetable » (service migrate).
          "shared": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "kinapp_cache"}}
# Durée de cache de l'annuaire (secondes) : niki n'est lu qu'une fois par période.
KINAPP_DIRECTORY_TTL = env.int("KINAPP_DIRECTORY_TTL", default=460)
# Archis (prom's <= cette valeur) retirés de l'annuaire ; 0 = personne retiré.
KINAPP_DIRECTORY_ARCHI_MAX_PROMS = env.int("KINAPP_DIRECTORY_ARCHI_MAX_PROMS", default=223)

# --- Sécurité des cookies -------------------------------------------------
SESSION_COOKIE_AGE = 60 * 60 * 24 * 46  # 46 jours : on reste connecté sur son blairal
KINAPP_SHARED_SESSION_HOURS = 12  # connexion depuis un poste partagé (caisse légère)
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# Derrière un reverse proxy qui termine le HTTPS : il doit envoyer X-Forwarded-Proto
# (Caddy du compose le relaie s'il fait confiance au proxy, voir TRUSTED_PROXIES).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
# La redirection http -> https est faite par le reverse proxy, pas par Django.
SECURE_SSL_REDIRECT = env.bool("DJANGO_SSL_REDIRECT", default=False)
# HSTS : à activer (ex. 31536000) une fois le HTTPS en place et vérifié.
SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=0)
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# --- API ------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_THROTTLE_RATES": {"login": env("KINAPP_LOGIN_RATE", default="10/min")},
}
# Bruteforce sur un compte, quelle que soit l'adresse IP : après N échecs, l'identifiant est
# refusé pendant M minutes.
KINAPP_LOGIN_MAX_FAILURES = env.int("KINAPP_LOGIN_MAX_FAILURES", default=5)
KINAPP_LOGIN_LOCK_MINUTES = env.int("KINAPP_LOGIN_LOCK_MINUTES", default=15)

# --- Identité : niki + LDAP -----------------------------------------------
# KINAPP_AUTH_MODE :
#   "mock" : comptes fictifs (dev), voir accounts/providers/mock.py
#   "niki" : identifiants vérifiés par niki, rôles lus dans le LDAP
KINAPP_AUTH_MODE = "mock" if TESTING else env("KINAPP_AUTH_MODE", default="mock")
if not DEBUG and KINAPP_AUTH_MODE == "mock" and not env.bool("KINAPP_ALLOW_MOCK_IN_PROD", default=False):
    raise RuntimeError("Le mode d'auth 'mock' est interdit en production (KINAPP_AUTH_MODE=niki).")

AUTHENTICATION_BACKENDS = ["accounts.backends.KinappBackend", "django.contrib.auth.backends.ModelBackend"]

NIKI = {
    # Méthode de vérification :
    #   "db"        : lecture directe de la table des comptes de niki (hash Django)
    #   "http"      : endpoint Django dédié dans niki (voir docs/niki.md)
    #   "ldap_bind" : bind LDAP si les comptes niki y sont aussi
    "METHOD": env("NIKI_METHOD", default="db"),
    # Tables et colonnes lues en mode "db" (schéma réel de niki, PostgreSQL "nikiDB").
    "DB_TABLE": env("NIKI_DB_TABLE", default="auth_user"),
    "DB_COL_ID": env("NIKI_DB_COL_ID", default="id"),
    "DB_COL_USERNAME": env("NIKI_DB_COL_USERNAME", default="username"),
    "DB_COL_PASSWORD": env("NIKI_DB_COL_PASSWORD", default="password"),
    "DB_COL_FIRST_NAME": env("NIKI_DB_COL_FIRST_NAME", default="first_name"),
    "DB_COL_LAST_NAME": env("NIKI_DB_COL_LAST_NAME", default="last_name"),
    "DB_COL_EMAIL": env("NIKI_DB_COL_EMAIL", default="email"),
    "DB_COL_ACTIVE": env("NIKI_DB_COL_ACTIVE", default="is_active"),
    # Fiche PG (héritage multi-tables Django). Vide = pas de fiche lue dans niki.
    "DB_PROFILE_TABLE": env("NIKI_DB_PROFILE_TABLE", default="appuser_utilisateur"),
    "DB_PROFILE_FK": env("NIKI_DB_PROFILE_FK", default="user_ptr_id"),
    "DB_COL_BUCQUE": env("NIKI_DB_COL_BUCQUE", default="bucque"),
    "DB_COL_FAMS": env("NIKI_DB_COL_FAMS", default="fams"),
    "DB_COL_PROMS": env("NIKI_DB_COL_PROMS", default="proms"),
    "DB_COL_CHAMBRE": env("NIKI_DB_COL_CHAMBRE", default="chambre"),
    "DB_COL_PHONE": env("NIKI_DB_COL_PHONE", default="phone"),
    # Cases de niki : seuls les comptes cochés « is gadz » OU « is conscrit » se connectent
    # et apparaissent dans l'annuaire (accounts/gadz.py ; l'annuaire masque en plus les
    # archis, voir KINAPP_DIRECTORY_ARCHI_MAX_PROMS). Vide = case ignorée. Demande
    # « GRANT SELECT (is_gadz, is_conscrit) ON appuser_utilisateur TO kinapp_ro ».
    "DB_COL_IS_GADZ": env("NIKI_DB_COL_IS_GADZ", default="is_gadz"),
    "DB_COL_IS_CONSCRIT": env("NIKI_DB_COL_IS_CONSCRIT", default="is_conscrit"),
    "LOGIN_URL": env("NIKI_LOGIN_URL", default=""),
    "API_TOKEN": env("NIKI_API_TOKEN", default=""),
    "TIMEOUT": env.int("NIKI_TIMEOUT", default=5),
}

# --- Kfet : BDD de GestionKIN (MySQL 5.5, latin1), en lecture seule ----------
# Connexion directe en PyMySQL : Django 5.2 n'accepte pas MySQL 5.5, et Kinapp ne
# fait que des SELECT. Vide = onglet Kfet désactivé.
KFET = {
    "DATABASE_URL": env("KFET_DATABASE_URL", default=""),
    "CHARSET": env("KFET_CHARSET", default="latin1"),
    # Rapprochement automatique compte niki -> fiche Kfet, dans l'ordre : téléphone, prénom + nom normalisés, email.
    "MATCH": env.list("KFET_MATCH", default=["phone", "name", "email"]),
    # Stats générales recalculées au plus une fois par période (secondes).
    "STATS_TTL": env.int("KFET_STATS_TTL", default=4677),
    "STATS_DAYS": env.int("KFET_STATS_DAYS", default=30),
    # La recherche de PG affiche-t-elle le solde des autres (comme le site Kfet) ?
    "SEARCH_SHOW_BALANCE": env.bool("KFET_SEARCH_SHOW_BALANCE", default=True),
    # Qui peut ouvrir la page de consos d'un autre PG : vide = tout PG connecté,
    # sinon des rôles séparés par des virgules (ex. "admin,zikfet").
    "OTHERS_PAGE_ROLES": env.list("KFET_OTHERS_PAGE_ROLES", default=[]),
    # Onglet C'vis : entité GestionKIN dont on liste les produits (table `entities`).
    "CVIS_ENTITY_ID": env.int("KFET_CVIS_ENTITY_ID", default=2),
    # Sans la colonne `produits.deleted`, un produit est « à la carte » s'il s'est vendu
    # dans ce nombre de jours.
    "CVIS_ACTIVE_DAYS": env.int("KFET_CVIS_ACTIVE_DAYS", default=180),
    # Un PG est prévenu quand son solde passe sous ce montant, en euros (kfet/solde.py).
    "LOW_BALANCE": Decimal(env("KFET_LOW_BALANCE", default="1")),
}

# --- Nouveau site Kfet (app `caisse`), sur une base à part dans Kinapp ----------
# En test : rien n'est écrit dans GestionKIN, les soldes n'ont aucun effet sur les vrais.
# Voir docs/caisse.md.
CAISSE = {
    # Groupes LDAP qui peuvent ouvrir le site. Vide = tous ceux qui ont un droit de caisse
    # (à faire le jour de l'ouverture).
    "ACCESS_GROUPS": [g.strip().lower() for g in env.list("CAISSE_ACCESS_GROUPS", default=["team_rezal"]) if g.strip()],
    # Groupes LDAP qui consultent tout le site (« Grip'ssO » dans niki).
    "VIEW_GROUPS": [g.strip().lower() for g in env.list("CAISSE_VIEW_GROUPS", default=["Grip'ssO"]) if g.strip()],
    # Groupes LDAP des trésoriers : droit « Trésorerie » partout (repas, revient et marge, fiche du mois).
    "TREASURER_GROUPS": [g.strip().lower() for g in env.list("CAISSE_TREASURER_GROUPS", default=["Grip'ssO"]) if g.strip()],
    # Groupes LDAP qui ont tous les droits de caisse.
    "ADMIN_GROUPS": [g.strip().lower() for g in env.list("CAISSE_ADMIN_GROUPS", default=["team_rezal"]) if g.strip()],
    # true = la copie de l'ancienne Kfet peut être refaite (efface toutes les opérations).
    # À passer à false dès que les soldes d'ici deviennent les vrais.
    "TEST_MODE": env.bool("CAISSE_TEST_MODE", default=True),
    # Un débucqueur annule ses propres débucquages pendant ce délai.
    "CANCEL_MINUTES": env.int("CAISSE_CANCEL_MINUTES", default=15),
    # true = un compte positif peut passer une fois en négat's, même sans le droit « négat's ».
    "ALLOW_DIP": env.bool("CAISSE_ALLOW_DIP", default=False),
    "MAX_AMOUNT": env.int("CAISSE_MAX_AMOUNT", default=1000),
    # Produits de l'ancienne Kfet qui sont en fait des rechargements (HelloAsso, Lydia).
    "SKIP_PRODUCT_IDS": env.list("CAISSE_SKIP_PRODUCT_IDS", default=["8309", "3222"]),
    # Nombre de proxys devant l'API (nginx de la rez, Caddy) : pour noter la bonne IP.
    "PROXIES": env.int("CAISSE_PROXIES", default=2),
}

# --- Machines à laver : page du site machines, lue en GET (lecture seule) ---------
# Vide = onglet Machines « non branché ». La page n'est relue qu'une fois par TTL.
MACHINES = {
    "URL": env("MACHINES_URL", default=""),
    "TIMEOUT": env.float("MACHINES_TIMEOUT", default=3),
    "TTL": env.int("MACHINES_TTL", default=60),
}

# --- Photos : dossiers d'un NAS Synology, lus par l'API File Station (lecture seule) ---
# URL, compte ou mot de passe vide = onglet Photos « pas encore branché ». Le compte NAS ne
# doit avoir que la lecture sur les dossiers photos (voir docs/photos.md). Kinapp ne fait
# que lister et télécharger : il ne crée, ne déplace et n'efface rien sur le NAS.
PHOTOS = {
    "NAS_URL": env("NAS_PHOTOS_URL", default="").rstrip("/"),
    "NAS_USER": env("NAS_PHOTOS_USER", default=""),
    "NAS_PASSWORD": env("NAS_PHOTOS_PASSWORD", default=""),
    # Empreinte SHA-256 du certificat du NAS (souvent autosigné) : la connexion https est
    # refusée si elle ne correspond pas. Vide = vérification normale des certificats.
    "NAS_FINGERPRINT": env("NAS_PHOTOS_FINGERPRINT", default="").replace(":", "").lower(),
    "TIMEOUT": env.float("NAS_PHOTOS_TIMEOUT", default=20),
    # Dossiers dont chaque sous-dossier devient un album (caché tant qu'un admin ne l'a pas
    # publié), séparés par des virgules. Ex. « /drive photss/Prom'ss,/drive photss/Drive 225 ».
    "ROOTS": env.list("NAS_PHOTOS_ROOTS", default=[]),
    "EXCLUDE": env.list("NAS_PHOTOS_EXCLUDE", default=["#recycle", "@eaDir", "#snapshot"]),
    "EXTENSIONS": env.list("NAS_PHOTOS_EXTENSIONS", default=["jpg", "jpeg", "png"]),
    # Miniatures et photos « en grand » faites par Kinapp (sans EXIF), jamais les originaux.
    "CACHE_DIR": Path(env("PHOTOS_CACHE_DIR", default=str(BASE_DIR / "photos-cache"))),
    "THUMB_PX": env.int("PHOTOS_THUMB_PX", default=400),
    "LARGE_PX": env.int("PHOTOS_LARGE_PX", default=1600),
    "QUALITY": env.int("PHOTOS_QUALITY", default=80),
    # Caddy sert les fichiers du cache après le contrôle de Django (X-Accel-Redirect).
    # false = Django les envoie lui-même (dev).
    "ACCEL": env.bool("PHOTOS_ACCEL", default=False),
    "PAGE_SIZE": env.int("PHOTOS_PAGE_SIZE", default=60),
    # Limites par PG et par jour, contre l'aspiration avec un compte volé (0 = originaux
    # désactivés). Au-delà : refus jusqu'au lendemain et alerte dans l'admin.
    "ORIGINALS_PER_DAY": env.int("PHOTOS_ORIGINALS_PER_DAY", default=50),
    "LARGE_PER_DAY": env.int("PHOTOS_LARGE_PER_DAY", default=1500),
    "THUMBS_PER_DAY": env.int("PHOTOS_THUMBS_PER_DAY", default=8000),
    # Nombre max de nouvelles photos traitées par passe horaire (0 = sans limite). La
    # première passe d'un gros album se lance plutôt à la main, la nuit (docs/photos.md).
    "MAX_PER_RUN": env.int("PHOTOS_MAX_PER_RUN", default=1500),
    # Groupes LDAP qui gèrent l'onglet depuis Kinapp (page Photos → Gérer) : dossiers,
    # publication, prom's qui voient chaque album, photos masquées, demandes de retrait.
    # Lus en direct dans le LDAP (pas besoin de se reconnecter). Les admins Kinapp aussi.
    "MANAGER_GROUPS": [g.lower() for g in env.list("PHOTOS_MANAGER_GROUPS", default=["phot_ss"])],
    # « Mes photos » : service de calcul des visages (conteneur « visages », profil compose du même
    # nom). Vide = la recherche ne tourne pas. Voir docs/mes-photos.md.
    "FACES_URL": env("VISAGES_URL", default="").rstrip("/"),
}

# --- Drive : dossiers d'équipe du NAS, avec le compte LDAP de chaque PG (File Station) ---
# Kinapp n'a pas de compte NAS pour le Drive : le PG donne son mot de passe (vérifié d'abord
# contre niki), Kinapp ouvre une session NAS à son nom et ne garde que le jeton, chiffré. Les
# droits sont ceux du NAS. Même NAS et même empreinte que Photos par défaut. Voir docs/drive.md.
DRIVE = {
    "ENABLED": env.bool("DRIVE_ENABLED", default=True),
    "NAS_URL": env("NAS_DRIVE_URL", default=PHOTOS["NAS_URL"]).rstrip("/"),
    "NAS_FINGERPRINT": env("NAS_DRIVE_FINGERPRINT", default=PHOTOS["NAS_FINGERPRINT"]).replace(":", "").lower(),
    "TIMEOUT": env.float("DRIVE_TIMEOUT", default=30),
    # Ajouté au login niki pour le NAS (ex. « @rezal.fr ») ; vide = login tel quel (vérifié).
    "ACCOUNT_SUFFIX": env("DRIVE_ACCOUNT_SUFFIX", default=""),
    # Durée de la connexion au Drive (le NAS garde ses jetons 7 jours par défaut).
    "SESSION_HOURS": env.int("DRIVE_SESSION_HOURS", default=168),
    # Taille max d'un envoi (le reverse proxy de la rez et Caddy laissent passer 100 Mo).
    "UPLOAD_MAX_MB": env.int("DRIVE_UPLOAD_MAX_MB", default=95),
    # Limites par PG et par jour (compte volé) ; admins exemptés.
    "DOWNLOADS_PER_DAY": env.int("DRIVE_DOWNLOADS_PER_DAY", default=400),
    "UPLOADS_PER_DAY": env.int("DRIVE_UPLOADS_PER_DAY", default=400),
    "THUMBS_PER_DAY": env.int("DRIVE_THUMBS_PER_DAY", default=8000),
}

# --- Éditeur de documents (ONLYOFFICE Docs, conteneur « office », profil compose « office ») ---
# Vide = pas d'éditeur : les documents se téléchargent seulement. Le navigateur charge
# l'éditeur sous PUBLIC_PATH (Caddy relaie vers le conteneur) ; le serveur de documents lit et
# rend les fichiers à Kinapp par le réseau Docker (CALLBACK_BASE), avec un jeton signé (JWT).
ONLYOFFICE = {
    "INTERNAL_URL": env("ONLYOFFICE_INTERNAL_URL", default="").rstrip("/"),
    "JWT_SECRET": env("ONLYOFFICE_JWT_SECRET", default=""),
    "PUBLIC_PATH": env("ONLYOFFICE_PUBLIC_PATH", default="/office").rstrip("/"),
    "CALLBACK_BASE": env("ONLYOFFICE_CALLBACK_BASE", default="http://api:7746").rstrip("/"),
    "SESSION_HOURS": env.int("ONLYOFFICE_SESSION_HOURS", default=24),
}
if ONLYOFFICE["INTERNAL_URL"] and ONLYOFFICE["JWT_SECRET"]:
    from urllib.parse import urlsplit as _urlsplit

    _cb_host = _urlsplit(ONLYOFFICE["CALLBACK_BASE"]).hostname
    if _cb_host and _cb_host not in ALLOWED_HOSTS and "*" not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_cb_host)  # le serveur de documents appelle « api:7746 »

# --- EDT de l'école : flux iCal public de Lise (ENSAM), lu en GET -----------------
# Aucun mot de passe : le flux ne demande que l'identifiant Lise (2024-1234) saisi par le
# PG dans son profil. Vide = cours désactivés. Voir ecole/lise.py.
LISE = {
    "ICAL_URL": env("LISE_ICAL_URL", default="https://lise.ensam.eu/ical_apprenant/{id}"),
    "TIMEOUT": env.float("LISE_TIMEOUT", default=8),
    # Lise relue au plus toutes les 15 min par PG (le bouton « Actualiser » : 1 fois par minute) ;
    # copie de secours gardée 7 jours.
    "TTL": env.int("LISE_TTL", default=900),
    "STALE_TTL": env.int("LISE_STALE_TTL", default=7 * 86400),
    "RETRY": env.int("LISE_RETRY", default=600),
    "PAST_DAYS": env.int("LISE_PAST_DAYS", default=56),
    "FUTURE_DAYS": env.int("LISE_FUTURE_DAYS", default=182),
    # Si Lise écrit l'heure de Paris suivie d'un « Z » (UTC) par erreur : à vérifier sur
    # un vrai flux (un cours de 8h doit s'afficher à 8h).
    "Z_IS_LOCAL": env.bool("LISE_Z_IS_LOCAL", default=False),
}

# --- Notes et absences, lues dans Lise avec le compte du PG (docs/notes-absences.md) ---
LISE_PORTAL = {
    "URL": env("LISE_PORTAL_URL", default="https://lise.ensam.eu").rstrip("/"),  # vide = onglets coupés
    "TIMEOUT": env.float("LISE_PORTAL_TIMEOUT", default=30),
    # Durée totale d'une lecture (4 à 10 requêtes). La première page après une connexion prend
    # 14 s (mesuré sur le vrai Lise le 2026-12-23), les autres 0,1 à 3 s.
    "DEADLINE": env.float("LISE_PORTAL_DEADLINE", default=45),
    # Lectures simultanées par processus : toujours moins que GUNICORN_THREADS (4), pour que
    # des connexions à Lise ne bloquent pas le reste de Kinapp.
    "PARALLEL": env.int("LISE_PORTAL_PARALLEL", default=2),
    "TTL": env.int("LISE_PORTAL_TTL", default=1800),  # copie plus vieille = relue à l'ouverture
    # « Rester connecté » coché ou non : durée de l'accès d'un appareil.
    "REMEMBER_DAYS": env.int("LISE_PORTAL_REMEMBER_DAYS", default=180),
    "SESSION_HOURS": env.int("LISE_PORTAL_SESSION_HOURS", default=12),
    "MAX_FAILURES": env.int("LISE_PORTAL_MAX_FAILURES", default=3),
    # Règle de l'école : pas plus de 20 % d'absences non justifiées dans une UE.
    "ABSENCE_LIMIT_PERCENT": env.int("LISE_ABSENCE_LIMIT_PERCENT", default=20),
    # Moyennes : nombre de votes pour relier un code Lise à une ligne de l'Excel.
    "VOTES": env.int("LISE_MOYENNES_VOTES", default=5),
}

# --- Recharge Kfet par HelloAsso, lancée depuis Kinapp -----------------------------
# Kinapp demande un lien de paiement au service de la VM HelloAsso (appel signé HMAC) ;
# c'est la VM qui parle à HelloAsso et qui crédite la Kfet. URL ou secret vide = onglet
# « pas encore branché » (hello.rezal.fr reste proposé). Voir docs/recharge.md.
HELLOASSO_RECHARGE = {
    "URL": env("HELLOASSO_RECHARGE_URL", default=""),
    "SECRET": env("HELLOASSO_RECHARGE_SECRET", default=""),
    "TIMEOUT": env.float("HELLOASSO_RECHARGE_TIMEOUT", default=15),
    # Adresse publique de Kinapp pour les retours HelloAsso (vide = déduite de la requête).
    "PUBLIC_URL": env("KINAPP_PUBLIC_URL", default=""),
    "MIN_CENTS": env.int("HELLOASSO_RECHARGE_MIN_CENTS", default=100),
    "MAX_CENTS": env.int("HELLOASSO_RECHARGE_MAX_CENTS", default=20000),
    "PRESETS": env.list("HELLOASSO_RECHARGE_PRESETS", default=["10", "20", "30", "50"]),
    "MAX_PER_10_MIN": env.int("HELLOASSO_RECHARGE_MAX_PER_10_MIN", default=5),
    # Produits GestionKIN des crédits HelloAsso, pour voir quand le crédit arrive.
    "KFET_PRODUCT_IDS": env.list("HELLOASSO_KFET_PRODUCT_IDS", default=["8309"]),
    # Le PG n'est jamais renvoyé ailleurs que chez HelloAsso.
    "REDIRECT_HOSTS": env.list("HELLOASSO_REDIRECT_HOSTS", default=["helloasso.com", "helloasso-sandbox.com"]),
    "FALLBACK_URL": env("HELLOASSO_FALLBACK_URL", default="https://hello.rezal.fr"),
    # Adresse préremplie sur la page HelloAsso (tout le monde habite à la même adresse).
    # Vide = rien d'envoyé. Dans le .env, pas dans le dépôt.
    "PAYER_ADDRESS": env("HELLOASSO_PAYER_ADDRESS", default=""),
    "PAYER_ZIP_CODE": env("HELLOASSO_PAYER_ZIP_CODE", default=""),
    "PAYER_CITY": env("HELLOASSO_PAYER_CITY", default=""),
    "PAYER_COUNTRY": env("HELLOASSO_PAYER_COUNTRY", default="FRA"),
}

LDAP = {
    "URI": env("LDAP_URI", default=""),
    "BIND_DN": env("LDAP_BIND_DN", default="").strip(),  # vide = bind anonyme
    "BIND_PASSWORD": env("LDAP_BIND_PASSWORD", default="").strip(),
    "USER_BASE": env("LDAP_USER_BASE", default=""),
    # Annuaire de la rez : utilisateurs dans ou=users, identifiés par cn (= identifiant niki).
    "USER_FILTER": env("LDAP_USER_FILTER", default="(cn={username})"),
    "GROUP_BASE": env("LDAP_GROUP_BASE", default=""),
    # Groupes groupOfNames dans ou=groups.
    "GROUP_FILTER": env("LDAP_GROUP_FILTER", default="(member={dn})"),
    # Correspondance groupe LDAP (cn, sans tenir compte de la casse) -> rôle Kinapp,
    # Bind anonyme possible : BIND_DN vide. Com_int existe depuis le 2026-12-11.
    "GROUP_ROLE_MAP": env.dict(
        "LDAP_GROUP_ROLE_MAP",
        default=dict(p.split("=") for p in "team_rezal=admin|rezal,ViziO=admin,MT=admin,zt_cercle=zio,team_kfet=zikfet,Com_int=comm".split(",")),
    ),
    "ATTR_BUCQUE": env("LDAP_ATTR_BUCQUE", default=""),
    "ATTR_FAMS": env("LDAP_ATTR_FAMS", default=""),
    "ATTR_PROMS": env("LDAP_ATTR_PROMS", default=""),
}

# --- Informations (page Infos) et notifications push ---
# Rôles qui publient une info, rôles qui l'épinglent à l'accueil (rôles Kinapp, voir
# LDAP_GROUP_ROLE_MAP). Une info épinglée le reste PIN_MAX_DAYS jours au plus.
KINAPP_INFOS = {
    "PUBLISHER_ROLES": {r.strip().lower() for r in env.list("KINAPP_INFO_PUBLISHER_ROLES", default=["admin", "zio", "zikfet", "comm"])},
    "PINNER_ROLES": {r.strip().lower() for r in env.list("KINAPP_INFO_PINNER_ROLES", default=["admin", "zio", "zikfet", "comm"])},
    "PIN_MAX_DAYS": env.int("KINAPP_INFO_PIN_MAX_DAYS", default=7),
    # Photos d'une info (content/images.py) : le serveur les recompresse (WebP sans
    # métadonnées, côté le plus long ramené à IMAGE_PX) et ne garde jamais l'original.
    "IMAGES_MAX": env.int("KINAPP_INFO_IMAGES_MAX", default=10),
    "IMAGE_MAX_MB": env.int("KINAPP_INFO_IMAGE_MAX_MB", default=8),
    "IMAGE_PX": env.int("KINAPP_INFO_IMAGE_PX", default=2048),
    "IMAGE_QUALITY": env.int("KINAPP_INFO_IMAGE_QUALITY", default=80),
    # PDF joints à une info (content/documents.py).
    "DOCS_MAX": env.int("KINAPP_INFO_DOCS_MAX", default=5),
    "DOC_MAX_MB": env.int("KINAPP_INFO_DOC_MAX_MB", default=10),
}
# Journal de l'administration des rôles : durée de conservation (purge_profils).
KINAPP_LOG_DAYS = env.int("KINAPP_LOG_DAYS", default=365)
# Votes : qui était présent et qui a voté, effacés tant de jours après la séance (purge_profils).
KINAPP_VOTE_DAYS = env.int("KINAPP_VOTE_DAYS", default=30)
# Sondages : effacés avec leurs réponses tant de jours après leur clôture (purge_profils).
KINAPP_SURVEY_DAYS = env.int("KINAPP_SURVEY_DAYS", default=365)
# Web Push (VAPID). Clés générées par `manage.py vapid_keys`, uniquement dans le .env.
# Clé privée vide = notifications désactivées (rien n'est proposé aux PG).
PUSH = {
    "VAPID_PUBLIC_KEY": env("VAPID_PUBLIC_KEY", default="").strip(),
    "VAPID_PRIVATE_KEY": env("VAPID_PRIVATE_KEY", default="").strip(),
    "VAPID_SUBJECT": env("VAPID_SUBJECT", default="").strip(),  # mailto:… ou https://…
    "TTL": env.int("PUSH_TTL", default=2 * 86400),  # durée de garde chez le service push
    "TIMEOUT": env.float("PUSH_TIMEOUT", default=10),
    "WORKERS": env.int("PUSH_WORKERS", default=8),
    # Services push acceptés (suffixes de nom d'hôte) : Chrome/Android, Safari/iPhone,
    # Firefox, Edge. Le serveur n'envoie jamais ailleurs (pas de requête vers le réseau local).
    "ALLOWED_HOSTS": [h.strip().lower() for h in env.list("PUSH_ALLOWED_HOSTS", default=[
        "fcm.googleapis.com", "android.googleapis.com", "push.apple.com",
        "push.services.mozilla.com", "notify.windows.com",
    ])],
    # En test : envoi dans la requête, pas dans un fil à part.
    "ASYNC": not TESTING,
}

# --- Confidentialité, mentions légales, règles d'usage ---
# Les vraies coordonnées vont dans le .env (jamais dans le repo public). Champ vide =
# « à compléter » affiché sur la page. Textes à faire relire par le bureau.
KINAPP_LEGAL = {
    "ORG_NAME": env("KINAPP_LEGAL_ORG_NAME", default=""),          # éditeur : l'asso
    "ORG_ADDRESS": env("KINAPP_LEGAL_ORG_ADDRESS", default=""),
    "ORG_ID": env("KINAPP_LEGAL_ORG_ID", default=""),              # n° RNA ou SIREN
    "DIRECTOR": env("KINAPP_LEGAL_DIRECTOR", default=""),          # directeur de publication (fonction)
    "CONTACT_EMAIL": env("KINAPP_LEGAL_CONTACT_EMAIL", default=""),  # contact du bureau / données perso
    "HOST_NAME": env("KINAPP_LEGAL_HOST_NAME", default=""),        # hébergeur
    "HOST_ADDRESS": env("KINAPP_LEGAL_HOST_ADDRESS", default=""),
    # Durée sans connexion après laquelle un profil Kinapp est supprimé (purge_profils).
    "RETENTION_DAYS": env.int("KINAPP_RETENTION_DAYS", default=365),
    # Changer la version fait réaccepter les règles d'usage à tout le monde.
    "TERMS_VERSION": env("KINAPP_TERMS_VERSION", default="2027-01-visages"),
    "UPDATED": env("KINAPP_LEGAL_UPDATED", default="4 décembre 2026"),
}

# Journaux sur la sortie standard : `docker compose logs` (rotation par Docker).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"std": {"format": "%(asctime)s %(levelname)s %(name)s : %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "std"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
}
