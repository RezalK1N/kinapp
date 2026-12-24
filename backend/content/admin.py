from django import forms
from django.contrib import admin
from django.db import models

from . import log
from .models import (
    AssociationPage,
    Audience,
    Bool,
    Event,
    News,
    NewsDocument,
    NewsImage,
    PublishRole,
    RoleRight,
    Tag,
)


class LoggedAdmin(admin.ModelAdmin):
    """Écrit aussi dans le journal de Kinapp ce qui est changé depuis /admin (accès de secours)."""

    def log_addition(self, request, obj, message):
        log.add(request.user, f"a créé « {obj} » depuis /admin")
        return super().log_addition(request, obj, message)

    def log_change(self, request, obj, message):
        log.add(request.user, f"a modifié « {obj} » depuis /admin")
        return super().log_change(request, obj, message)

    def log_deletions(self, request, queryset):
        for obj in queryset:
            log.add(request.user, f"a supprimé « {obj} » depuis /admin")
        return super().log_deletions(request, queryset)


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


class NewsDocumentInline(admin.TabularInline):
    """PDF joints : on peut en retirer, pas en ajouter (l'ajout, contrôlé, passe par la publication)."""

    model = NewsDocument
    extra = 0
    fields = readonly_fields = ("name", "size")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("label", "audience", "order")


@admin.register(AssociationPage)
class AssociationPageAdmin(admin.ModelAdmin):
    list_display = ("audience", "tagline", "published", "updated_at", "updated_by")
    list_filter = ("published",)
    exclude = ("logo", "cover")  # images recompressées : elles passent par la page de la boquette


@admin.register(News)
class NewsAdmin(AudienceFilteredAdmin):
    inlines = [NewsImageInline, NewsDocumentInline]
    list_display = ("title", "status", "pinned_until", "author", "created_at")
    list_filter = ("status", "audiences")
    search_fields = ("title", "body")
    filter_horizontal = ("audiences", "tags")


class ChannelRightInline(admin.TabularInline):
    """Sur la fiche d'un canal : les rôles qui y ont un droit précis."""

    model = RoleRight
    extra = 0
    fields = ("role", "level", "event_level")
    verbose_name = "droit précis d'un rôle sur ce canal"
    verbose_name_plural = "droits précis des rôles sur ce canal (les droits généraux sont sur la fiche du rôle)"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(target=RoleRight.Target.AUDIENCE)


@admin.register(Audience)
class AudienceAdmin(LoggedAdmin):
    list_display = ("label", "key", "kind", "value", "publisher_users", "active", "order")
    list_editable = ("active", "order")
    list_filter = ("kind", "active")
    search_fields = ("label", "value", "publisher_users")
    inlines = [ChannelRightInline]


@admin.register(Bool)
class BoolAdmin(LoggedAdmin):
    """Accès de secours : les bool'ss se valident dans la page Administration de Kinapp."""

    list_display = ("name", "boquette", "user", "state", "created_at")
    list_filter = ("state", "boquette")
    search_fields = ("name", "boquette", "user__username")
    raw_id_fields = ("user", "reviewed_by")


class RoleRightInline(admin.TabularInline):
    model = RoleRight
    extra = 1
    fields = ("target", "audience", "level", "event_level")
    autocomplete_fields = ("audience",)


@admin.register(PublishRole)
class PublishRoleAdmin(LoggedAdmin):
    """Accès de secours : les rôles se règlent dans la page Administration de Kinapp."""

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and obj.locked)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and not (obj and obj.locked)

    inlines = [RoleRightInline]
    formfield_overrides = {models.TextField: {"widget": forms.Textarea(attrs={"rows": 2, "cols": 80})}}
    list_display = ("name", "members", "rights_summary", "can_pin", "active", "order")
    list_editable = ("active", "order")
    search_fields = ("name", "ldap_groups", "users")
    change_list_template = "admin/content/publishrole/change_list.html"
    fieldsets = (
        (None, {"fields": ("name", "description", "active", "order")}),
        ("Membres (un seul critère suffit)", {
            "fields": ("ldap_groups", "proms", "users", "kinapp_roles", "zidents", "everyone"),
            "description": "Les groupes LDAP se gèrent dans niki (menu « Groupes » de la fiche). "
                           "Kinapp les lit en direct : un changement compte en 5 minutes, sans reconnexion.",
        }),
        ("Droits", {
            "fields": ("can_pin", "can_suspend", "can_manage_channels", "can_view_log", "can_manage_roles",
                       "can_manage_votes"),
            "description": "Droits par canal ci-dessous : aucun, proposer (soumis à validation), publier, "
                           "ou valider (publier + accepter les propositions + modifier ou retirer les "
                           "publications des autres). Un droit sur un canal précis remplace, pour ce rôle, "
                           "les droits généraux (« Toutes les prom's »…). Un PG garde le plus fort de ses rôles.",
        }),
    )

    @admin.display(description="membres")
    def members(self, role):
        parts = []
        if role.everyone:
            parts.append("tous les PG")
        if role.zidents:
            parts.append("tous les Zidents")
        parts += [x for x in (role.ldap_groups, role.kinapp_roles, role.users) if x]
        return " · ".join(parts) or "–"

    @admin.display(description="droits")
    def rights_summary(self, role):
        return " · ".join(
            f"{r.audience.label if r.audience_id else r.get_target_display()} : {r.get_level_display()}"
            for r in role.rights.select_related("audience")
        ) or "–"

    def get_urls(self):
        from django.urls import path

        return [
            path("verifier/", self.admin_site.admin_view(self.check_view), name="content_publishrole_check"),
        ] + super().get_urls()

    def check_view(self, request):
        """Droits d'un PG, tels que Kinapp les calcule (rôles, canaux, associations)."""
        from django.contrib.auth import get_user_model
        from django.template.response import TemplateResponse

        from .models import Level
        from .rights import ALL, Rights

        login = request.GET.get("login", "").strip()
        ctx = {**self.admin_site.each_context(request), "title": "Droits d'un PG", "login": login, "opts": self.model._meta}
        if login:
            user = get_user_model().objects.filter(username__iexact=login).first()
            if user is None:
                ctx["error"] = "Aucun compte Kinapp avec cet identifiant (le PG doit s'être connecté une fois)."
            else:
                r = Rights(user)
                ctx["found"] = user
                ctx["roles"] = r.roles
                ctx["can_pin"] = r.can_pin
                ctx["rows"] = [("Tout le monde", Level(r.level(ALL)).label)] + [
                    (a.label, Level(r.level(a)).label) for a in r.channels(Level.PROPOSE)
                ]
                ctx["groups"] = sorted(r.groups)
        return TemplateResponse(request, "admin/content/publishrole/check.html", ctx)


@admin.register(Event)
class EventAdmin(AudienceFilteredAdmin):
    list_display = ("title", "start", "end", "location", "source", "status", "author")
    list_filter = ("source", "status", "audiences")
    filter_horizontal = ("audiences", "tags")
    date_hierarchy = "start"
    search_fields = ("title", "location")
