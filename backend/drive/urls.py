from django.urls import path

from . import office, views

urlpatterns = [
    path("drive/status", views.status_view),
    path("drive/connect", views.connect),
    path("drive/disconnect", views.disconnect),
    path("drive/spaces", views.spaces),
    path("drive/list", views.listing),
    path("drive/search", views.search),
    path("drive/thumb", views.thumb),
    path("drive/download", views.download),
    path("drive/upload", views.upload),
    path("drive/mkdir", views.mkdir),
    path("drive/office/open", views.office_open),
    # Appelées par le serveur de documents (réseau Docker, requêtes signées), pas par le navigateur.
    path("drive/office/file/<str:token>", office.file_view),
    path("drive/office/callback/<str:token>", office.callback_view),
]
