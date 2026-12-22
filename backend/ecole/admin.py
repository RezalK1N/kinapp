from django.contrib import admin

from .models import Subject


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    """UE et nombre d'heures. Les appareils reliés à Lise ne sont pas montrés ici, exprès."""

    list_display = ("name", "code", "semester", "hours", "keywords")
    list_editable = ("hours",)
    list_filter = ("semester",)
    search_fields = ("name", "code", "keywords")
