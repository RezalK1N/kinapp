from django.contrib import admin

from .models import Event, News


@admin.register(News)
class NewsAdmin(admin.ModelAdmin):
    list_display = ("title", "pinned", "author", "created_at")
    list_filter = ("pinned",)
    search_fields = ("title", "body")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "start", "end", "location", "source", "author")
    list_filter = ("source",)
    date_hierarchy = "start"
    search_fields = ("title", "location")
