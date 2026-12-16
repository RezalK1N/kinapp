from django.urls import path

from . import views

urlpatterns = [
    path("fams/arbre", views.arbre),
    path("fams/membres", views.membres),
    path("fams/membres/<int:pk>", views.membre),
]
