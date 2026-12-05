from django.contrib import admin

from .models import PushSubscription


@admin.register(PushSubscription)
class PushSubscriptionAdmin(admin.ModelAdmin):
    """Lecture et suppression seulement : les abonnements viennent des appareils."""

    list_display = ("user", "service", "created_at", "last_seen_at")
    search_fields = ("user__username",)
    fields = ("user", "service", "created_at", "last_seen_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
