from django.urls import path

from . import cvis, views

urlpatterns = [
    path("kfet/me", views.me),
    path("kfet/me/history", views.my_history),
    path("kfet/me/claim", views.claim),
    path("kfet/stats", views.general_stats),
    path("kfet/search", views.search),
    path("kfet/pg/<int:pg_id>", views.pg_page),
    path("kfet/pg/<int:pg_id>/history", views.pg_history),
    path("kfet/claims", views.claims),
    path("kfet/claims/<int:link_id>/<str:decision>", views.decide),
    path("cvis/products", cvis.products),
]
