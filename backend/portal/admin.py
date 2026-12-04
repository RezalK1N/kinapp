from django.contrib import admin

from .models import Service


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "url", "required_roles", "shortcut", "coming_soon", "order", "active")
    list_editable = ("order", "active", "shortcut")
