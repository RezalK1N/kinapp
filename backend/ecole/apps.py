from django.apps import AppConfig


class EcoleConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ecole"
    verbose_name = "École (Lise)"

    def ready(self):
        from . import signals  # noqa: F401
