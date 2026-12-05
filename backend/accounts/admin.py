from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "bucque", "custom_bucque", "kgibs", "custom_fams", "custom_proms", "fams", "proms", "roles", "synced_at")
    search_fields = ("user__username", "bucque", "fams")
    readonly_fields = ("user", "bucque", "fams", "proms", "roles", "synced_at")
    exclude = ("lise_id",)  # donnée du PG seul, inutile à la maintenance
