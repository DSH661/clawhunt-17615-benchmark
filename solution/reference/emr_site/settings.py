# -*- coding: utf-8 -*-
"""EMR (medical) settings — every value comes from environment variables so the same
code base runs in Harbor, native PostgreSQL or CI without edits.

DB:      EMR_DB_HOST / EMR_DB_PORT / EMR_DB_USER / EMR_DB_PASSWORD / EMR_DB_NAME
Django:  EMR_DEBUG ("1"/"0", default 0) / EMR_SECRET_KEY
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SECRET_KEY = os.environ.get(
    "EMR_SECRET_KEY", "dev-only-insecure-secret-key-not-for-production-17615"
)
DEBUG = os.environ.get("EMR_DEBUG", "0") == "1"

ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get("EMR_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",") if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "apps.core",
    "apps.visit",
    "apps.labs",
    "apps.booking",
    "apps.rx",
    "apps.billing",
    "apps.audit",
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("EMR_DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("EMR_DB_PORT", "5432"),
        "USER": os.environ.get("EMR_DB_USER", "postgres"),
        "PASSWORD": os.environ.get("EMR_DB_PASSWORD", ""),
        "NAME": os.environ.get("EMR_DB_NAME", "emr"),
        "CONN_MAX_AGE": int(os.environ.get("EMR_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }
}

MIDDLEWARE = [
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "emr_site.urls"
WSGI_APPLICATION = "emr_site.wsgi.application"

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
