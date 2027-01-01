from pathlib import Path

import environ
from celery.schedules import crontab
from django.contrib.messages import constants as messages

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CSRF_TRUSTED_ORIGINS=(list, ["http://localhost:8000", "http://127.0.0.1:8000"]),
    DJANGO_SECURE_SSL_REDIRECT=(bool, True),
    DJANGO_HSTS_SECONDS=(int, 31536000),
    EXCHANGE_RATE_API_BASE_URL=(str, "https://v6.exchangerate-api.com/v6"),
    EXCHANGE_RATE_API_KEY=(str, ""),
    EXCHANGE_RATE_BASE_CURRENCY=(str, "USD"),
    SITE_URL=(str, "http://localhost:8000"),
    DB_CONN_MAX_AGE=(int, 60),
)

env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me-key-please-set-env")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env("CSRF_TRUSTED_ORIGINS")

EXCHANGE_RATE_API_BASE_URL = env("EXCHANGE_RATE_API_BASE_URL").rstrip("/")
EXCHANGE_RATE_API_KEY = env("EXCHANGE_RATE_API_KEY")
EXCHANGE_RATE_BASE_CURRENCY = env("EXCHANGE_RATE_BASE_CURRENCY").upper()

# Brevo Transactional Email API
BREVO_API_URL = env("BREVO_API_URL", default="https://api.brevo.com/v3/smtp/email")
BREVO_API_KEY = env("BREVO_API_KEY", default="")

SITE_URL = env("SITE_URL").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django_celery_beat",
    # Local apps
    "apps.accounts",
    "apps.core",
    "apps.clients",
    "apps.billing",
    "apps.vendors",
    "apps.checklist",
    "apps.documents",
    "apps.reports",
    "apps.dashboards",
    "apps.notifications",
    "apps.mcp_server",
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

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.company_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASE_URL = env("DATABASE_URL", default="")
if DATABASE_URL:
    DATABASES = {"default": env.db("DATABASE_URL")}
    DATABASES["default"]["CONN_MAX_AGE"] = env("DB_CONN_MAX_AGE")
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if not DEBUG
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        ),
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
FORMS_URLFIELD_ASSUME_HTTPS = True

# Security hardening (automatically strict when DJANGO_DEBUG=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if not DEBUG:
    if "insecure" in SECRET_KEY or SECRET_KEY == "change-me-in-production":
        raise ValueError("Refusing to start in production (DEBUG=False) with an insecure DJANGO_SECRET_KEY.")
    SECURE_SSL_REDIRECT = env("DJANGO_SECURE_SSL_REDIRECT")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env("DJANGO_HSTS_SECONDS")
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# Structured stdout logging for Docker / Gunicorn / Celery
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[{asctime}] {levelname} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO" if not DEBUG else "WARNING",
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "WARNING" if not DEBUG else "INFO",
            "propagate": False,
        },
        "apps": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

# File upload cap (20 MB)
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024

# Celery configuration
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_ENABLE_UTC = False
CELERY_BEAT_SCHEDULE = {
    "mark-overdue-invoices-daily": {
        "task": "apps.notifications.tasks.mark_overdue_invoices_task",
        "schedule": crontab(hour=0, minute=15),
    },
    "sync-exchange-rates-daily": {
        "task": "apps.notifications.tasks.sync_exchange_rates_task",
        "schedule": crontab(hour=6, minute=0),
    },
    "process-recurring-invoices-daily": {
        "task": "apps.notifications.tasks.process_recurring_invoices_task",
        "schedule": crontab(hour=8, minute=0),
    },
    "send-payment-reminders-daily": {
        "task": "apps.notifications.tasks.send_payment_reminders_task",
        "schedule": crontab(hour=9, minute=30),
    },
}

# Outgoing email uses Brevo Transactional Email API (BREVO_API_KEY in .env)
DEFAULT_FROM_EMAIL = "billing@nustapaisa.local"

# Remote MCP Server & OAuth 2.1 (PKCE S256) settings
MCP_PROTOCOL_VERSION = "2025-03-26"
MCP_STATIC_TOKEN = env("MCP_STATIC_TOKEN", default="")
MCP_OAUTH_ACCESS_TOKEN_TTL = env.int("MCP_OAUTH_ACCESS_TOKEN_TTL", default=3600)
MCP_OAUTH_REFRESH_TOKEN_TTL = env.int("MCP_OAUTH_REFRESH_TOKEN_TTL", default=30 * 24 * 3600)
MCP_OAUTH_CODE_TTL = env.int("MCP_OAUTH_CODE_TTL", default=300)

# Messages mapped for Tailwind alerts
MESSAGE_TAGS = {
    messages.DEBUG: "debug",
    messages.INFO: "info",
    messages.SUCCESS: "success",
    messages.WARNING: "warning",
    messages.ERROR: "error",
}
