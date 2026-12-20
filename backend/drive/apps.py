from django.apps import AppConfig


class DriveConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "drive"
    verbose_name = "Drive"

    def ready(self):
        from . import signals  # noqa: F401
