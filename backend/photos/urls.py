from django.urls import path

from . import faces, manage, views

urlpatterns = [
    # Page Administration, onglet « Reconnaissance faciale »
    path("administration/reconnaissance", faces.access_list),
    path("administration/reconnaissance/<str:username>", faces.access_detail),
    path("administration/reconnaissance/<str:username>/validation", faces.review),
    path("administration/reconnaissance/<str:username>/<int:pk>", faces.review_image),
    path("administration/visages", faces.albums),
    # « Mes photos » : le PG donne ses photos de référence, puis voit celles où il est
    path("photos/moi", faces.mine),
    path("photos/moi/trouvees", faces.found),
    path("photos/moi/trouvees/<int:pk>", faces.not_me),
    path("photos/moi/<int:pk>", faces.mine_photo),
    path("photos/albums", views.albums),
    path("photos/albums/<int:pk>", views.album),
    # Gestion (phot'ss et admins)
    path("photos/gestion", manage.overview),
    path("photos/gestion/dossiers", manage.folder_create),
    path("photos/gestion/dossiers/<int:pk>", manage.folder_detail),
    path("photos/gestion/albums/<int:pk>", manage.album_detail),
    path("photos/gestion/photos/<int:pk>", manage.photo_detail),
    path("photos/gestion/retraits", manage.removals),
    path("photos/gestion/retraits/<int:pk>", manage.removal_decide),
    path("photos/gestion/actualiser", manage.refresh),
    path("photos/<int:pk>/original", views.original),
    path("photos/<int:pk>/retrait", views.removal),
    path("photos/<int:pk>/<str:size>", views.image),
]
