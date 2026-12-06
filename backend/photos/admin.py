from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html

from .index import refresh_counts
from .models import Album, Photo, RemovalRequest


@admin.register(Album)
class AlbumAdmin(admin.ModelAdmin):
    """Les albums sont créés (cachés) par l'indexation à partir des dossiers du NAS :
    il suffit de cocher « publié », et de corriger titre et date si besoin."""

    list_display = ("title", "visible", "date", "photo_count", "path", "missing", "indexed_at", "last_error")
    list_editable = ("visible", "date")
    list_filter = ("visible", "missing")
    search_fields = ("title", "path")
    readonly_fields = ("path", "photo_count", "missing", "indexed_at", "last_error", "created_at")
    raw_id_fields = ("cover",)
    actions = ["publish", "unpublish"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Publier")
    def publish(self, request, qs):
        qs.update(visible=True)
        self.message_user(request, "Publié. Les miniatures arrivent à la prochaine indexation (chaque heure).")

    @admin.action(description="Ne plus publier")
    def unpublish(self, request, qs):
        qs.update(visible=False)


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
    list_display = ("created_at", "apercu", "photo", "user", "reason", "status", "handled_at")
    list_filter = ("status",)
    readonly_fields = ("photo", "apercu", "user", "reason", "created_at", "handled_at", "status")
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
        qs.update(status=RemovalRequest.ACCEPTED, handled_at=now)
        refresh_counts()
        self.message_user(request, "Retrait confirmé. Le fichier reste sur le NAS : le supprimer là-bas si besoin.")

    @admin.action(description="Refuser (remettre la photo)")
    def refuse(self, request, qs):
        now = timezone.now()
        for r in qs:
            Photo.objects.filter(pk=r.photo_id).update(hidden=False)
        qs.update(status=RemovalRequest.REFUSED, handled_at=now)
        refresh_counts()
        self.message_user(request, "Photo remise en ligne.", messages.WARNING)
