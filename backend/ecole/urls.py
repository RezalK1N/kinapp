from django.urls import path

from . import views

urlpatterns = [
    path("edt", views.edt),
    path("lise/connect", views.lise_connect),
    path("lise/disconnect", views.lise_disconnect),
    path("lise/notes", views.notes),
    path("lise/absences", views.absences),
    path("lise/moyennes", views.averages),
    path("lise/moyennes/vote", views.vote),
]
