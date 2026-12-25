from django.urls import path

from . import views

urlpatterns = [
    path("sondages", views.surveys),
    path("sondages/cibles", views.choices),
    path("sondages/pg", views.people),
    path("sondages/<int:pk>", views.survey),
    path("sondages/<int:pk>/reponse", views.respond),
    path("sondages/<int:pk>/resultats", views.results),
    path("sondages/<int:pk>/export", views.export),
    path("sondages/<int:pk>/clore", views.close),
    path("sondages/<int:pk>/valider", views.review),
]
