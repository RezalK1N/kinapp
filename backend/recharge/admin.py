from django.contrib import admin

from .models import RechargeRequest


@admin.register(RechargeRequest)
class RechargeRequestAdmin(admin.ModelAdmin):
    """Suivi des demandes faites depuis Kinapp (lecture seule : le vrai crédit est dans la Kfet)."""

    list_display = ("created_at", "user", "kfet_label", "euros", "status", "payer_prefilled", "order_ref", "checkout_intent_id")
    list_filter = ("status", "payer_prefilled")
    search_fields = ("user__username", "kfet_label", "checkout_intent_id", "order_ref")
    readonly_fields = [f.name for f in RechargeRequest._meta.fields]

    @admin.display(description="montant")
    def euros(self, obj):
        return f"{obj.amount_cents / 100:.2f} €"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
