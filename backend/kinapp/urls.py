from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from .health import health

urlpatterns = [
    path("api/health", health),
    path("admin/", admin.site.urls),
    path("api/", include("accounts.urls")),
    path("api/", include("content.urls")),
    path("api/", include("portal.urls")),
    path("api/", include("kfet.urls")),
    path("api/", include("machines.urls")),
    path("api/", include("recharge.urls")),
    path("api/", include("ecole.urls")),
    path("api/", include("notifs.urls")),
    path("api/", include("photos.urls")),
    path("api/", include("fams.urls")),
    path("api/", include("drive.urls")),
    path("api/", include("caisse.urls")),
    path("api/", include("votes.urls")),
    path("api/", include("surveys.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
