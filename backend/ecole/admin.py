from django.contrib import admin

from .models import CourseUnit, Evaluation, EvaluationLink, Subject


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    """UE et nombre d'heures. Les appareils reliés à Lise ne sont pas montrés ici, exprès."""

    list_display = ("name", "code", "semester", "hours", "keywords")
    list_editable = ("hours",)
    list_filter = ("semester",)
    search_fields = ("name", "code", "keywords")


class EvaluationInline(admin.TabularInline):
    model = Evaluation
    extra = 0


@admin.register(CourseUnit)
class CourseUnitAdmin(admin.ModelAdmin):
    list_display = ("sheet", "code", "name", "group", "coef")
    list_display_links = ("code",)
    list_filter = ("sheet",)
    inlines = [EvaluationInline]


@admin.register(EvaluationLink)
class EvaluationLinkAdmin(admin.ModelAdmin):
    """Corriger un lien mal voté, ou le supprimer pour refaire voter. Qui a voté quoi n'est pas
    montré (et effacé une fois le lien fait)."""

    list_display = ("note_code", "sheet", "evaluation", "score", "created")
    list_filter = ("sheet",)
    list_select_related = ("evaluation__unit",)
    search_fields = ("note_code", "evaluation__name")
    readonly_fields = ("score", "created")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "evaluation":
            kwargs["queryset"] = Evaluation.objects.select_related("unit")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
