from django.urls import path

from . import views

urlpatterns = [
    path("kfet/me", views.me),
    path("kfet/me/history", views.my_history),
    path("kfet/stats", views.general_stats),
    path("kfet/search", views.search),
]
