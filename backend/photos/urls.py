from django.urls import path

from . import views

urlpatterns = [
    path("photos/albums", views.albums),
    path("photos/albums/<int:pk>", views.album),
    path("photos/<int:pk>/original", views.original),
    path("photos/<int:pk>/retrait", views.removal),
    path("photos/<int:pk>/<str:size>", views.image),
]
