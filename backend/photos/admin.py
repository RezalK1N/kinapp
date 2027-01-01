from django.contrib import admin, messages
from django.shortcuts import redirect
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html

from . import index, nas
from .index import refresh_counts
from .models import Album, Folder, Photo, QuotaAlert, RemovalRequest


@admin.register(Album)
class AlbumAdmin(admin.ModelAdmin):
    """Les albums sont créés (cachés) par l'indexation à partir des dossiers du NAS :
    il suffit de cocher « publié », et de corriger titre et date si besoin."""

    list_display = ("title", "visible", "proms", "folder", "date", "photo_count", "path", "missing", "indexed_at",
                    "last_error")
    list_editable = ("visible", "date")
    list_filter = ("visible", "missing", "folder")
    search_fields = ("title", "path")
    readonly_fields = ("path", "face_search", "photo_count", "missing", "indexed_at", "last_error", "created_at")
    raw_id_fields = ("cover",)
    actions = ["publish", "unpublish"]

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        own = [path("actualiser/", self.admin_site.admin_view(self.refresh), name="photos_album_refresh")]
        return own + super().get_urls()

    def refresh(self, request):
        """Bouton « Actualiser maintenant » : la passe démarre dans la minute (service jobs)."""
        if request.method != "POST" or not self.has_change_permission(request):
            return redirect("admin:photos_album_changelist")
        if not nas.configured():
            self.message_user(request, "Le NAS n'est pas branché (NAS_PHOTOS_* vides).", messages.ERROR)
        else:
            index.request_refresh()
            self.message_user(request, "Actualisation demandée : elle démarre dans la minute. Recharge la page "
                                       "dans quelques minutes pour voir les nouveaux albums et photos.")
        return redirect("admin:photos_album_changelist")

    def changelist_view(self, request, extra_context=None):
        last = index.last_run()
        status = "Dernière actualisation : " + (
            timezone.localtime(last).strftime("%d/%m à %Hh%M") if last else "jamais")
        if index.refresh_requested():
            status += " · actualisation demandée, en attente"
        status += ". Automatique toutes les heures."
        return super().changelist_view(request, {**(extra_context or {}), "photos_refresh_status": status})

    @admin.action(description="Publier")
    def publish(self, request, qs):
        qs.update(visible=True)
        self.message_user(request, "Publié. Les miniatures arrivent à la prochaine actualisation (chaque heure, ou bouton « Actualiser maintenant »).")

    @admin.action(description="Ne plus publier")
    def unpublish(self, request, qs):
        qs.update(visible=False)


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    """Dossiers de l'onglet Photos (rangement dans Kinapp seulement). Les phot'ss les gèrent
    aussi depuis l'appli : Photos → Gérer."""

    list_display = ("title", "parent", "order")
    list_editable = ("order",)
    search_fields = ("title",)


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ("name", "apercu", "album", "taken_at", "hidden", "ready", "missing", "failed")
    list_filter = ("hidden", "ready", "missing", "failed", "album")
    search_fields = ("name", "path")
    list_editable = ("hidden",)
    readonly_fields = [f.name for f in Photo._meta.fields if f.name != "hidden"] + ["apercu"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="aperçu")
    def apercu(self, obj):
        if not obj.ready:
            return "-"
        return format_html('<img src="/api/photos/{}/thumb" style="height:60px">', obj.pk)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        refresh_counts()


@admin.register(RemovalRequest)
class RemovalRequestAdmin(admin.ModelAdmin):
    list_display = ("created_at", "apercu", "photo", "user", "reason", "status", "handled_at", "handled_by")
    list_filter = ("status",)
    readonly_fields = ("photo", "apercu", "user", "reason", "created_at", "handled_at", "handled_by", "status")
    actions = ["accept", "refuse"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="aperçu")
    def apercu(self, obj):
        if not obj.photo.ready:
            return obj.photo.name
        return format_html('<img src="/api/photos/{}/thumb" style="height:60px" title="{}">', obj.photo_id, obj.photo.path)

    @admin.action(description="Confirmer le retrait (la photo reste masquée)")
    def accept(self, request, qs):
        now = timezone.now()
        for r in qs:
            Photo.objects.filter(pk=r.photo_id).update(hidden=True)
        qs.update(status=RemovalRequest.ACCEPTED, handled_at=now, handled_by=request.user)
        refresh_counts()
        self.message_user(request, "Retrait confirmé. Le fichier reste sur le NAS : le supprimer là-bas si besoin.")

    @admin.action(description="Refuser (remettre la photo)")
    def refuse(self, request, qs):
        now = timezone.now()
        for r in qs:
            Photo.objects.filter(pk=r.photo_id).update(hidden=False)
        qs.update(status=RemovalRequest.REFUSED, handled_at=now, handled_by=request.user)
        refresh_counts()
        self.message_user(request, "Photo remise en ligne.", messages.WARNING)


@admin.register(QuotaAlert)
class QuotaAlertAdmin(admin.ModelAdmin):
    """Comptes qui ont atteint une limite du jour : un PG normal n'y arrive pas. Si ce
    n'est pas lui, son mot de passe niki est sans doute connu de quelqu'un d'autre."""

    list_display = ("created_at", "user", "kind", "day")
    list_filter = ("kind",)
    readonly_fields = ("user", "day", "kind", "created_at")

    def has_add_permission(self, request):
        return False
