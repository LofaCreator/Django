"""Локальная конфигурация учебного проекта."""

import os
from pathlib import Path

# Корень проекта Learn11. От него считаются пути к шаблонам, файлам и базе.
BASE_DIR = Path(__file__).resolve().parent.parent
# Ключ по умолчанию и DEBUG предназначены для локальной учебной демонстрации.
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "local-demo-only-learn11-django")
DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
# Подключение приложений. Здесь зарегистрированы study.
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "study",
]
# До вызова представления Django подключает сессию, защиту CSRF и request.user.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
# Здесь Django ищет HTML. Список страниц и их адресов см. в config/urls.py.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"
# SQLite хранит данные в db.sqlite3. В режиме IMMEDIATE транзакция записи начинается сразу.
# Одновременную запись ограничивает SQLite. select_for_update в ней не блокирует строки.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 10},
    }
}
# Приложение использует нашу модель User с ролями. Пароли проверяют валидаторы ниже.
AUTH_USER_MODEL = "study.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + name}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
# Часовой пояс влияет на localdate() при проверке сроков сдачи работ.
LANGUAGE_CODE = "ru"
TIME_ZONE = "Europe/Moscow"
USE_I18N = USE_TZ = True
# static — поставляемые с проектом стили, скрипты и обложки. media — загрузки пользователей.
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Имена маршрутов для входа, перенаправления после входа и выхода.
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "desk"
LOGOUT_REDIRECT_URL = "home"
