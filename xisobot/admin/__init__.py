"""The owner's admin site, made with Django. It works on the bot's own database.

The bot's tables belong to SQLAlchemy (`xisobot/db.py`); Django reads them through unmanaged models. Django creates only
its own tables, for logins. Broadcasts are written here and sent by the bot (`xisobot/broadcast.py`).
"""

import hashlib
from pathlib import Path

import django
from django.conf import settings as django_settings
from django.core.asgi import get_asgi_application
from django.core.management import call_command
from sqlalchemy.engine import make_url
from starlette.applications import Starlette
from starlette.routing import Mount

from ..config import Settings
from ..web.app import FreshFiles

FOLDER = Path(__file__).parent


def _database(url: str) -> dict:
    u = make_url(url)
    if u.get_backend_name() == "sqlite":
        # The bot already put the file in WAL mode, so both can use it at the same time.
        options = {"timeout": 20, "transaction_mode": "IMMEDIATE"}
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": Path(u.database).resolve(), "OPTIONS": options}
    return {
        "ENGINE": "django.db.backends.postgresql", "NAME": u.database, "USER": u.username or "", "PASSWORD": u.password or "",
        "HOST": u.host or "", "PORT": u.port or "",
    }  # fmt: skip


def configure(settings: Settings) -> None:
    if django_settings.configured:
        return
    django_settings.configure(
        # Changes with the bot token, which only signs everyone out.
        SECRET_KEY=hashlib.sha256(b"xisobot admin " + settings.bot_token.encode()).hexdigest(),
        ALLOWED_HOSTS=["127.0.0.1", "localhost", settings.admin_host],
        DATABASES={"default": _database(settings.database_url)},
        INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "xisobot.admin"],
        MIDDLEWARE=[
            "django.middleware.security.SecurityMiddleware",
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.middleware.common.CommonMiddleware",
            "django.middleware.csrf.CsrfViewMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.middleware.clickjacking.XFrameOptionsMiddleware",
        ],
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "APP_DIRS": True,
                "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
            }
        ],
        ROOT_URLCONF="xisobot.admin.urls",
        AUTH_PASSWORD_VALIDATORS=[
            {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
            {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
            {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
        ],
        DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
        LANGUAGE_CODE="uz",
        USE_TZ=True,
        TIME_ZONE=settings.timezone,
        LOGIN_URL="login",
        LOGIN_REDIRECT_URL="dashboard",
        LOGOUT_REDIRECT_URL="login",
        SESSION_COOKIE_NAME="xisobot_admin",
        SESSION_COOKIE_SAMESITE="Strict",
        MEDIA_ROOT=Path(settings.media_dir).resolve(),
        FILE_UPLOAD_MAX_MEMORY_SIZE=11 * 1024 * 1024,
        DATA_UPLOAD_MAX_MEMORY_SIZE=12 * 1024 * 1024,
        LOGGING_CONFIG=None,
        CLICK_READY=bool(settings.click_service_id and settings.click_merchant_id and settings.click_secret_key),
    )
    django.setup()


def create_admin(settings: Settings) -> Starlette:
    configure(settings)
    call_command("migrate", verbosity=0, interactive=False)
    return Starlette(routes=[Mount("/static", FreshFiles(directory=FOLDER / "static")), Mount("/", get_asgi_application())])
