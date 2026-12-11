from django.urls import path

from . import views

urlpatterns = [
    path("fams/arbre", views.arbre),
]
