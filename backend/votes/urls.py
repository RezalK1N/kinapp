from django.urls import path

from . import views

urlpatterns = [
    path("votes", views.meetings),
    path("votes/<int:pk>", views.meeting),
    path("votes/<int:pk>/gestion", views.manage),
    path("votes/<int:pk>/action", views.meeting_action),
    path("votes/<int:pk>/code", views.code),
    path("votes/<int:pk>/entree", views.enter),
    path("votes/<int:pk>/presents", views.attendance_add),
    path("votes/<int:pk>/presents/<str:username>", views.attendance_remove),
    path("votes/<int:pk>/scrutins", views.poll_create),
    path("votes/scrutins/<int:pk>", views.poll_detail),
    path("votes/scrutins/<int:pk>/action", views.poll_action),
    path("votes/scrutins/<int:pk>/code", views.unlock),
    path("votes/scrutins/<int:pk>/bulletin", views.vote),
    path("votes/scrutins/<int:pk>/votants/<str:username>", views.vote_remove),
]
