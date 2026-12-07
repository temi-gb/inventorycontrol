from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = config("DJANGO_SECRET_KEY", default="insecure-dev-key")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="*", cast=Csv())

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "control",
    "warehouses",
    "items",
    "suppliers",
    "reporting",
    "purchasing",
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "inventorycontrol.urls"
WSGI_APPLICATION = "inventorycontrol.wsgi.application"

# MySQL when DB_USER is set (as in the existing .env), otherwise a local SQLite file so the API runs with zero setup.
if config("DB_USER", default=""):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "HOST": config("DB_HOST", default="127.0.0.1"),
            "NAME": config("DB_NAME", default="inventorycontrol"),
            "USER": config("DB_USER"),
            "PASSWORD": config("DB_PASS", default=""),
            "PORT": config("DB_PORT", default="3306"),
            "CONN_MAX_AGE": config("DB_MAX_AGE", default=60, cast=int),
        }
    }
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": config("SQLITE_PATH", default=str(BASE_DIR / "db.sqlite3"))}}

REST_FRAMEWORK = {
    # Postman: "Authorization: Token <key>" (from POST /api/auth/token/) or plain Basic auth.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["api.permissions.RolePermission"],
    "DEFAULT_RENDERER_CLASSES": ["api.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "api.exceptions.handler",
    "DEFAULT_THROTTLE_RATES": {"login": config("LOGIN_THROTTLE", default="10/min")},
}

CORS_ALLOW_ALL_ORIGINS = config("CORS_ALLOW_ALL_ORIGINS", default=DEBUG, cast=bool)
CORS_ALLOWED_ORIGINS = config("CORS_ALLOWED_ORIGINS", default="", cast=Csv())

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
