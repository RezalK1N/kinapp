from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from .models import Event, News
from .permissions import PublisherOrReadOnly
from .serializers import EventSerializer, NewsSerializer


class NewsViewSet(viewsets.ModelViewSet):
    serializer_class = NewsSerializer
    permission_classes = [PublisherOrReadOnly]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = News.objects.select_related("author__profile")
        if self.request.query_params.get("mine") == "1":
            qs = qs.filter(author=self.request.user)
        limit = self.request.query_params.get("limit")
        if self.action == "list" and limit and limit.isdigit():
            qs = qs[: int(limit)]
        return qs

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)


def _day_start(value, name):
    d = parse_date(value)
    if d is None:
        raise ValidationError({name: "Date attendue au format AAAA-MM-JJ."})
    return timezone.make_aware(datetime.combine(d, time.min))


class EventViewSet(viewsets.ModelViewSet):
    """Liste des événements. Par défaut : à venir (et en cours aujourd'hui).
    Filtres : ?from=AAAA-MM-JJ&to=AAAA-MM-JJ (to inclus), ?source=kinapp|ecole, ?mine=1.
    La période garde les événements qui la chevauchent : une soirée commencée la veille
    et pas encore finie fait partie de la semaine affichée."""

    serializer_class = EventSerializer
    permission_classes = [PublisherOrReadOnly]

    def get_queryset(self):
        qs = Event.objects.select_related("author__profile")
        if self.action != "list":
            return qs
        params = self.request.query_params
        if params.get("mine") == "1":
            return qs.filter(author=self.request.user).order_by("-start")
        start = _day_start(params["from"], "from") if params.get("from") else timezone.localtime().replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        qs = qs.filter(Q(start__gte=start) | Q(end__gt=start))
        if params.get("source"):
            qs = qs.filter(source=params["source"])
        if params.get("to"):
            qs = qs.filter(start__lt=_day_start(params["to"], "to") + timedelta(days=1))
        return qs

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not obj.editable_in_kinapp:
            raise PermissionDenied("Cet événement vient d'une autre source, il se modifie là-bas.")

    @action(detail=False)
    def next(self, request):
        """Prochain événement, pour la carte de l'accueil."""
        event = Event.objects.filter(start__gte=timezone.now()).order_by("start").first()
        return Response(self.get_serializer(event).data if event else None)
