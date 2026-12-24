from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf", views.csrf),
    path("auth/login", views.login_view),
    path("auth/logout", views.logout_view),
    path("me", views.me),
    path("me/avatar", views.avatar),
    path("me/accept-terms", views.accept_terms),
    path("me/delete", views.delete_me),
    path("legal", views.legal),
    path("annuaire", views.annuaire),
]
