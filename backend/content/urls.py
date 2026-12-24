from django.urls import path
from rest_framework.routers import SimpleRouter

from . import boquettes, bools, manage, tags
from .views import EventViewSet, NewsViewSet

router = SimpleRouter(trailing_slash=False)
router.register("news", NewsViewSet, basename="news")
router.register("events", EventViewSet, basename="events")

urlpatterns = router.urls + [
    # Mes bool'ss (page Compte) et leur validation.
    path("boolss", bools.mine),
    path("boolss/boquettes", bools.boquettes),
    path("boolss/<int:pk>", bools.remove),
    path("administration/boolss", bools.overview),
    path("administration/boolss/<int:pk>", bools.decide),
    # Pages des boquettes et tags des publications.
    path("boquettes", boquettes.overview),
    path("boquettes/<slug:key>", boquettes.detail),
    path("boquettes/<slug:key>/membres/<str:username>", boquettes.member),
    path("tags", tags.available),
    path("administration/tags", tags.create),
    path("administration/tags/<slug:key>", tags.detail),
    # Page Administration (rôles, PG, canaux, journal) et page du Zident.
    path("administration", manage.overview),
    path("administration/roles", manage.role_create),
    path("administration/roles/<int:pk>", manage.role_detail),
    path("administration/canaux", manage.channel_create),
    path("administration/canaux/<slug:key>", manage.channel_detail),
    path("administration/associations/<slug:key>", manage.association),
    path("administration/pg", manage.people_search),
    path("administration/pg/<str:username>", manage.person),
    path("administration/pg/<str:username>/suspension", manage.suspension),
    path("administration/journal", manage.journal),
]
