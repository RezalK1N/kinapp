from rest_framework.routers import SimpleRouter

from .views import EventViewSet, NewsViewSet

router = SimpleRouter(trailing_slash=False)
router.register("news", NewsViewSet, basename="news")
router.register("events", EventViewSet, basename="events")

urlpatterns = router.urls
