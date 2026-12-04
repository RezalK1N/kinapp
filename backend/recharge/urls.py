from django.urls import path

from . import views

urlpatterns = [
    path("recharge", views.recharge),
    path("recharge/<uuid:rid>", views.recharge_status),
]
