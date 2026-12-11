from django.contrib import admin

from .models import Audience, Event, News, NewsImage


class AudienceFilteredAdmin(admin.ModelAdmin):
    """Dans /admin aussi, une publication pour une audience n'est visible que de ses membres
    et de son auteur : les admins Kinapp (team_rezal) ne lisent pas les infos du Cercle."""

    def get_queryset(self, request):
        from .audiences import visible_q

        qs = super().get_queryset(request)
        return qs.filter(pk__in=qs.model.objects.filter(visible_q(request.user)).values("pk"))


class NewsImageInline(admin.TabularInline):
    """Photos déjà compressées : on peut en retirer, pas en ajouter (l'ajout passe par
    la page Publication, qui compresse)."""

    model = NewsImage
    extra = 0
    fields = ("image", "width", "height", "order")
    readonly_fields = ("image", "width", "height")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(News)
class NewsAdmin(AudienceFilteredAdmin):
    inlines = [NewsImageInline]
    list_display = ("title", "pinned_until", "author", "created_at")
    list_filter = ("audiences",)
    search_fields = ("title", "body")
    filter_horizontal = ("audiences",)


@admin.register(Audience)
class AudienceAdmin(admin.ModelAdmin):
    list_display = (
        "label", "key", "kind", "value", "publisher_groups", "publisher_users", "open_to_publishers",
        "members_can_publish", "active", "order",
    )
    list_editable = ("active", "order")
    search_fields = ("label", "value", "publisher_users")


@admin.register(Event)
class EventAdmin(AudienceFilteredAdmin):
    list_display = ("title", "start", "end", "location", "source", "author")
    list_filter = ("source", "audiences")
    filter_horizontal = ("audiences",)
    date_hierarchy = "start"
    search_fields = ("title", "location")
