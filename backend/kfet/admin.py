from django.contrib import admin

from .models import KfetLink


@admin.register(KfetLink)
class KfetLinkAdmin(admin.ModelAdmin):
    list_display = ("user", "kfet_user_id", "method", "checked_at")
    list_filter = ("method",)
    search_fields = ("user__username", "user__last_name", "user__profile__bucque")
