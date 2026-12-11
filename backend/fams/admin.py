from django.contrib import admin

from .models import FamsMember


@admin.register(FamsMember)
class FamsMemberAdmin(admin.ModelAdmin):
    list_display = ("proms", "fams", "bucque", "last_name", "first_name", "username", "locked")
    list_filter = ("proms", "locked")
    search_fields = ("bucque", "last_name", "first_name", "fams", "username")
