"""Interface graphique de la base du nouveau site Kfet (/admin, « Nouveau site Kfet »).

Tout se consulte, se cherche, se trie et s'exporte. PG, produits, catégories, lieux, droits et
textes se modifient ici. Le journal d'argent et les soldes sont en lecture seule : un solde ne
change que par une opération de la caisse, sinon il ne correspondrait plus à son historique.
"""
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.forms import CheckboxSelectMultiple, ModelForm, MultipleChoiceField
from django.urls import reverse
from django.utils.html import format_html

from . import access, ledger
from .models import (Account, ApiKey, AuditLog, Category, Config, Entity, Line, Market, MarketItem, Meal, MealGuest, Product,
                     Right, Story, Supply, SupplyLine, Ticket)


@admin.action(description="Exporter la sélection en CSV (Excel)")
def export_csv(modeladmin, request, queryset):
    from .exports import csv_response

    fields = modeladmin.model._meta.fields
    return csv_response(modeladmin.model._meta.model_name, [str(f.verbose_name) for f in fields], (
        [getattr(o, f.name) for f in fields]
        for o in queryset.select_related(*[f.name for f in fields if f.many_to_one or f.one_to_one])))


class Base(admin.ModelAdmin):
    actions = [export_csv]
    list_per_page = 100

    def save_model(self, request, obj, form, change):
        """Même verrou que la caisse, et seuls les champs modifiés sont écrits : enregistrer une
        fiche ouverte depuis dix minutes ne remet pas un ancien stock."""
        with transaction.atomic():
            ledger._lock()
            obj.save(update_fields=form.changed_data) if change else obj.save()

    def has_delete_permission(self, request, obj=None):
        return False  # archiver un PG, retirer un produit de la carte


class ReadOnly(Base):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class AccountForm(ModelForm):
    def clean_archived(self):
        if self.cleaned_data["archived"] and self.instance.pk and Account.objects.get(pk=self.instance.pk).balance != 0:
            raise ValidationError("Le solde doit être à 0 € avant d'archiver ce PG.")
        return self.cleaned_data["archived"]


@admin.register(Account)
class AccountAdmin(Base):
    form = AccountForm
    list_display = ("__str__", "fams", "proms", "last_name", "first_name", "balance", "negative_since", "debitable", "archived")
    list_filter = ("archived", "debitable", ("negative_since", admin.EmptyFieldListFilter), "proms")
    search_fields = ("bucque", "fams", "first_name", "last_name", "email")
    readonly_fields = ("balance", "negative_since", "operations", "legacy_id", "created_at")

    @admin.display(description="opérations")
    def operations(self, obj):
        return format_html('<a href="{}?account__id__exact={}">Voir ses opérations</a>',
                           reverse("admin:caisse_ticket_changelist"), obj.pk) if obj.pk else "-"


class LineInline(ReadOnlyInline):
    model = Line


@admin.register(Ticket)
class TicketAdmin(ReadOnly):
    list_display = ("seq", "created_at", "entity", "account", "kind", "amount", "balance_after", "reason", "operator_name")
    list_filter = ("kind", "entity", "method")
    list_select_related = ("entity", "account")
    search_fields = ("account__bucque", "account__last_name", "reason", "operator_name", "lines__label")
    date_hierarchy = "created_at"
    inlines = [LineInline]

    def lookup_allowed(self, lookup, value, request=None):
        return lookup == "account__id__exact" or super().lookup_allowed(lookup, value, request)


@admin.register(Line)
class LineAdmin(ReadOnly):
    list_display = ("ticket", "label", "category", "quantity", "unit_price", "unit_cost", "total")
    list_filter = ("category",)
    list_select_related = ("ticket",)
    search_fields = ("label",)


@admin.register(Entity)
class EntityAdmin(Base):
    list_display = ("name", "active", "register_ips")
    readonly_fields = ("legacy_id",)


@admin.register(Category)
class CategoryAdmin(Base):
    list_display = ("name", "entity", "color", "kitchen")
    list_filter = ("entity",)
    search_fields = ("name",)
    readonly_fields = ("legacy_id",)


@admin.register(Product)
class ProductAdmin(Base):
    list_display = ("name", "code", "category", "price", "cost", "stock", "low_stock", "level", "active")
    list_filter = ("active", "category__entity", "level", "category")
    list_select_related = ("category",)
    search_fields = ("name", "code")
    readonly_fields = ("legacy_id",)


class SupplyLineInline(ReadOnlyInline):
    model = SupplyLine


@admin.register(Supply)
class SupplyAdmin(ReadOnly):
    list_display = ("id", "created_at", "entity", "supplier", "total", "operator_name")
    list_filter = ("entity",)
    search_fields = ("supplier", "lines__label")
    inlines = [SupplyLineInline]


class MarketItemInline(ReadOnlyInline):
    model = MarketItem


@admin.register(Market)
class MarketAdmin(ReadOnly):
    list_display = ("id", "entity", "started_at", "ended_at", "operator_name")
    inlines = [MarketItemInline]


class MealGuestInline(ReadOnlyInline):
    model = MealGuest


@admin.register(Meal)
class MealAdmin(ReadOnly):
    list_display = ("title", "entity", "total", "min_balance", "status", "created_by", "created_at", "closed_by", "closed_at")
    list_filter = ("status", "entity")
    search_fields = ("title", "guests__account__bucque")
    inlines = [MealGuestInline]


@admin.register(Config)
class ConfigAdmin(ReadOnly):
    """Se règle dans l'onglet Administration du site."""

    list_display = ("__str__", "topup_level", "gift_level", "adjust_level")


@admin.register(ApiKey)
class ApiKeyAdmin(ReadOnly):
    list_display = ("name", "user", "created_at", "used_at")
    exclude = ("digest",)

    def has_delete_permission(self, request, obj=None):
        return admin.ModelAdmin.has_delete_permission(self, request, obj)


class RightForm(ModelForm):
    perms = MultipleChoiceField(label="droits", choices=list(access.PERMS.items()), widget=CheckboxSelectMultiple)

    def clean(self):
        data = super().clean()
        if access.ADMIN in (data.get("perms") or []) and data.get("entity"):
            raise ValidationError("L'administration se donne pour tous les points de vente (lieu vide).")
        return data


@admin.register(Right)
class RightAdmin(Base):
    form = RightForm
    list_display = ("user", "entity", "level", "summary", "remote", "active")
    list_filter = ("entity", "active")
    search_fields = ("user__username", "user__first_name", "user__last_name")

    @admin.display(description="droits")
    def summary(self, obj):
        return ", ".join(access.PERMS[p] for p in access.PERMS if p in obj.perms)

    def has_delete_permission(self, request, obj=None):
        return admin.ModelAdmin.has_delete_permission(self, request, obj)


@admin.register(Story)
class StoryAdmin(Base):
    list_display = ("title", "period", "order", "author_name", "updated_at")
    readonly_fields = ("author_name",)

    def has_delete_permission(self, request, obj=None):
        return admin.ModelAdmin.has_delete_permission(self, request, obj)


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnly):
    list_display = ("created_at", "user_name", "action", "detail", "ip")
    search_fields = ("user_name", "action", "detail")
    date_hierarchy = "created_at"
