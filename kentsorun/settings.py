"""Kent Sorun Bildirim - Django ayarları.

Geliştirmede SQLite kullanılır. Canlı ortam ayarları ortam değişkenleriyle verilir:
  DJANGO_DEBUG=1            -> hata ayıklama modu (yalnızca geliştirmede)
  DJANGO_SECRET_KEY=...     -> verilmezse proje klasöründe .secret_key dosyası üretilir
  DJANGO_ALLOWED_HOSTS=a,b  -> ek alan adları (PythonAnywhere adresleri zaten izinli)
"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _gizli_anahtar():
    anahtar = os.environ.get("DJANGO_SECRET_KEY")
    if anahtar:
        return anahtar
    dosya = BASE_DIR / ".secret_key"
    if not dosya.exists():
        dosya.write_text(secrets.token_urlsafe(50))
    return dosya.read_text().strip()


SECRET_KEY = _gizli_anahtar()
DEBUG = os.environ.get("DJANGO_DEBUG") == "1"

ALLOWED_HOSTS = ["localhost", "127.0.0.1", ".pythonanywhere.com"]
ALLOWED_HOSTS += [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "sikayet",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "kentsorun.urls"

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
                "sikayet.context_processors.menuler",
            ],
        },
    },
]

WSGI_APPLICATION = "kentsorun.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTHENTICATION_BACKENDS = ["sikayet.backends.EpostaIleGiris"]
AUTH_USER_MODEL = "sikayet.Kullanici"
LOGIN_URL = "giris"
LOGIN_REDIRECT_URL = "yonlendir"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "static"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Fotoğraf yükleme sınırı (bayt)
FOTOGRAF_MAKS_BOYUT = 6 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024

# OpenStreetMap harita ve adres servisleri, isteğin hangi siteden geldiğini (Referer) ister;
# Django'nun varsayılanı "same-origin" bunu göndermez ve haritalar "Access blocked" görünür.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

SESSION_COOKIE_HTTPONLY = True
if not DEBUG:
    SESSION_COOKIE_SECURE = os.environ.get("DJANGO_HTTPS", "1") == "1"
    CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # http:// ile gelen ziyaretçi https:// adresine yönlendirilir (aksi halde giriş çerezi gönderilmez)
    SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE
    SECURE_CONTENT_TYPE_NOSNIFF = True
