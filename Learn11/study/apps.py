from django.apps import AppConfig
from django.db.backends.signals import connection_created


# Для поиска без учёта регистра в SQLite приводим к одному виду и «Python», и «python».
# Функция вызывается через Func в views.catalog.
def register_casefold(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        connection.connection.create_function(
            "casefold", 1, lambda s: s.casefold() if s else s, deterministic=True
        )


class StudyConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "study"
    verbose_name = "Онлайн-обучение"

    # После загрузки приложения подписываемся на создание каждого соединения с базой.
    def ready(self):
        connection_created.connect(register_casefold)
