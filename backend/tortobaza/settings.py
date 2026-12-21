"""
Django settings for tortobaza project.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "django-insecure-hq&ty(g-ja^q32n15s^o_qf$sh+nb2lr4-ocff&194o@b&r5t^"

DEBUG = True

ALLOWED_HOSTS = ["*"]
CSRF_TRUSTED_ORIGINS = [
    "https://dev.sweet-chill.ge",
    "https://sweet-chill.ge",
    "https://www.sweet-chill.ge",
]
META_FEED_BRAND = "Sweet Chill"
USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "modeltranslation",
    "django.contrib.admin",
    "hijack",
    "hijack.contrib.admin",
    "rest_framework",
    "corsheaders",
    "accounts",
    "catalog",
    "cart",
    "orders",
    "attendance",
    "crm",
    "delivery",
    "menu",
    "inventory",
    "rsge",
    "wishlist",
    "audit",
    "tortobaza",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "tortobaza.middleware.AdminRussianMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "hijack.middleware.HijackUserMiddleware",
    "tortobaza.middleware.FinanceScopeMiddleware",
    "tortobaza.middleware.CanLoginMiddleware",
    "audit.middleware.AuditMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "cart.middleware.CartTokenMiddleware",
]

ROOT_URLCONF = "tortobaza.urls"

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

WSGI_APPLICATION = "tortobaza.wsgi.application"


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "init_command": "PRAGMA journal_mode=WAL;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    },
    "personal": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "personal.sqlite3",
    },
}

DATABASE_ROUTERS = ["tortobaza.db_router.FinanceRouter"]


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


LANGUAGE_CODE = "en"
FIRST_DAY_OF_WEEK = 1
TIME_ZONE = "Asia/Tbilisi"
USE_I18N = True
USE_TZ = True

LANGUAGES = [
    ("en", "English"),
    ("ka", "Georgian"),
    ("ru", "Russian"),
]

LOCALE_PATHS = [BASE_DIR / "locale"]

MODELTRANSLATION_DEFAULT_LANGUAGE = "en"
MODELTRANSLATION_LANGUAGES = ("en", "ka", "ru")


STATIC_URL = "static/"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_REDIRECT_URL = "/admin/"
LOGOUT_REDIRECT_URL = "/admin/auth/user/"


REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PAGINATION_CLASS": "tortobaza.pagination.DefaultPagination",
    "PAGE_SIZE": 20,
}


CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    "accept",
    "accept-encoding",
    "authorization",
    "content-type",
    "dnt",
    "origin",
    "user-agent",
    "x-csrftoken",
    "x-requested-with",
    "x-cart-token",
]


CART_TOKEN_COOKIE_NAME = "cart_token"
CART_TOKEN_COOKIE_MAX_AGE = 60 * 60 * 24 * 30
CART_TOKEN_HEADER = "HTTP_X_CART_TOKEN"

SITE_URL = os.environ.get("SITE_URL", "https://sweet-chill.ge").rstrip("/")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
TELEGRAM_CRM_CHAT_ID = os.environ.get("TELEGRAM_CRM_CHAT_ID", "")
TELEGRAM_LEADS_CHAT_ID = os.environ.get("TELEGRAM_LEADS_CHAT_ID", "")
TELEGRAM_READY_CAKES_CHAT_ID = os.environ.get("TELEGRAM_READY_CAKES_CHAT_ID", "")
TELEGRAM_API_ID = os.environ.get("TELEGRAM_API_ID", "")
TELEGRAM_API_HASH = os.environ.get("TELEGRAM_API_HASH", "")
TELEGRAM_USER_SESSION = os.environ.get("TELEGRAM_USER_SESSION", "")
SOCIAL_INGEST_TOKEN = os.environ.get("SOCIAL_INGEST_TOKEN", "")
TELEGRAM_RESOLVE_STATE_PATH = os.environ.get("TELEGRAM_RESOLVE_STATE_PATH", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
GOOGLE_ROUTES_API_KEY = os.environ.get("GOOGLE_ROUTES_API_KEY", "")
FIREBASE_CREDENTIALS_FILE = os.environ.get("FIREBASE_CREDENTIALS_FILE", "")
WHATSAPP_OWA_BASE_URL = os.environ.get("WHATSAPP_OWA_BASE_URL", "http://localhost:2785").rstrip("/")
WHATSAPP_OWA_SESSION_ID = os.environ.get("WHATSAPP_OWA_SESSION_ID", "")
WHATSAPP_OWA_API_KEY = os.environ.get("WHATSAPP_OWA_API_KEY", "")
SENDER_GE_API_KEY = os.environ.get("SENDER_GE_API_KEY", "")

LIBERTY_PAY_MERCHANT = os.environ.get("LIBERTY_PAY_MERCHANT", "SWEETCHILL")
LIBERTY_PAY_SECRET = os.environ.get("LIBERTY_PAY_SECRET", "")
LIBERTY_PAY_URL = os.environ.get("LIBERTY_PAY_URL", "https://www.pay.ge/pay")
LIBERTY_PAY_TESTMODE = os.environ.get("LIBERTY_PAY_TESTMODE", "0")
LIBERTY_PAY_ENABLED = os.environ.get("LIBERTY_PAY_ENABLED")
PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID", "")
PAYPAL_CLIENT_SECRET = os.environ.get("PAYPAL_CLIENT_SECRET", "")
PAYPAL_API_URL = os.environ.get("PAYPAL_API_URL", "https://api-m.paypal.com").rstrip("/")
PAYPAL_ENABLED = os.environ.get("PAYPAL_ENABLED", "")
NBG_RATES_URL = "https://nbg.gov.ge/gw/api/ct/monetarypolicy/currencies/en/json/"
FLOWWOW_WEBHOOK_SECRET = os.environ.get("FLOWWOW_WEBHOOK_SECRET", "")
FLOWWOW_API_TOKEN = os.environ.get("FLOWWOW_API_TOKEN")
FLOWWOW_SHOP_ID = os.environ.get("FLOWWOW_SHOP_ID")
RS_SU = os.environ.get("RS_SU", "")
RS_SP = os.environ.get("RS_SP", "")
DB_BACKUP_DIR = os.environ.get("DB_BACKUP_DIR", "")

EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 465
EMAIL_USE_SSL = True
EMAIL_USE_TLS = False
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = "info@sweet-chill.ge"

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        },
        "inventory_file": {
            "class": "logging.FileHandler",
            "filename": LOG_DIR / "inventory.log",
        },
        "monrem_file": {
            "class": "logging.FileHandler",
            "filename": LOG_DIR / "monrem.log",
        },
    },
    "loggers": {
        "crm.flowwow": {
            "handlers": ["console"],
            "level": "INFO",
        },
        "crm.telegram": {
            "handlers": ["console"],
            "level": "INFO",
        },
        "inventory": {
            "handlers": ["console", "inventory_file"],
            "level": "INFO",
        },
        "orders.monrem": {
            "handlers": ["console", "monrem_file"],
            "level": "INFO",
        },
    },
}
