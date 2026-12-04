from django.contrib import admin, messages
from django.utils import timezone

from .models import KfetLink


@admin.register(KfetLink)
class KfetLinkAdmin(admin.ModelAdmin):
    """Voir et corriger à la main les liens compte niki -> fiche Kfet.

    Pour corriger : changer « id GestionKIN », mettre « trouvé par » sur « à la main »
    et l'état sur « relié ». Un lien manuel n'est jamais écrasé par le rapprochement auto.
    """

    list_display = ("user", "niki_name", "kfet_user_id", "kfet_fiche", "status", "method", "validated_by", "checked_at")
    list_filter = ("status", "method")
    search_fields = ("user__username", "user__first_name", "user__last_name", "user__profile__bucque", "kfet_user_id")
    list_editable = ("kfet_user_id", "status")
    raw_id_fields = ("user",)
    readonly_fields = ("kfet_fiche", "validated_by", "checked_at")
    actions = ["approve"]

    @admin.display(description="compte niki")
    def niki_name(self, obj):
        return f"{obj.user.first_name} {obj.user.last_name}".strip()

    @admin.display(description="fiche Kfet")
    def kfet_fiche(self, obj):
        from . import db
        from .linking import Matcher

        if not obj.kfet_user_id or not db.enabled():
            return "–"
        try:
            f = Matcher().by_id.get(obj.kfet_user_id)
        except db.KfetUnavailable:
            return "Kfet injoignable"
        if not f:
            return "introuvable (supprimée ?)"
        return f"{f['bucque'] or '?'} · {f['prenom'] or ''} {f['nom'] or ''} · {f['fams']} · {f['proms']}"

    def save_model(self, request, obj, form, change):
        # Toute correction faite ici est un lien manuel, validé par l'admin.
        if form.has_changed():
            obj.method, obj.validated_by = KfetLink.MANUAL, request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Valider les demandes sélectionnées")
    def approve(self, request, queryset):
        n = queryset.filter(status=KfetLink.PENDING).update(
            status=KfetLink.LINKED, validated_by=request.user, checked_at=timezone.now()
        )
        self.message_user(request, f"{n} demande(s) validée(s).", messages.SUCCESS)
