from django.contrib import admin

from .models import Audience, Event, News


@admin.register(News)
class NewsAdmin(admin.ModelAdmin):
    list_display = ("title", "pinned_until", "author", "created_at")
    list_filter = ("audiences",)
    search_fields = ("title", "body")
    filter_horizontal = ("audiences",)


@admin.register(Audience)
class AudienceAdmin(admin.ModelAdmin):
    list_display = (
        "label", "key", "kind", "value", "publisher_groups", "publisher_users", "members_can_publish", "active", "order"
    )
    list_editable = ("active", "order")
    search_fields = ("label", "value", "publisher_users")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "start", "end", "location", "source", "author")
    list_filter = ("source", "audiences")
    filter_horizontal = ("audiences",)
    date_hierarchy = "start"
    search_fields = ("title", "location")
