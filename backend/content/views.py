from datetime import datetime, time, timedelta

from django.db.models import BooleanField, Case, Count, Exists, OuterRef, Q, Value, When
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import log
from .models import Event, News, NewsLike, Status
from .permissions import EventPermission, InfoPublisherOrReadOnly
from .serializers import EventSerializer, NewsSerializer, ReviewSerializer


def reviewable_ids(model, user) -> list[int]:
    """Propositions que ce PG peut valider (droit « valider » sur leurs canaux)."""
    from .rights import can_review, rights_for

    if not user.is_authenticated or not rights_for(user).can_review():
        return []
    pending = model.objects.filter(status=Status.PENDING).exclude(author_id=user.pk)
    pending = pending.select_related("author__profile").prefetch_related("audiences")
    return [o.pk for o in pending if can_review(user, o)]


class ReviewMixin:
    """Propositions (droit « proposer ») : `?review=1` liste celles que je peux valider,
    `POST <id>/review {"decision": "accept"|"refuse", "note": "…"}` décide.
    Une proposition n'est visible que de son auteur et de ses valideurs."""

    model = None

    def _base(self):
        from .audiences import visible_q

        user = self.request.user
        ids = set(self.model.objects.filter(visible_q(user)).values_list("pk", flat=True))
        if self.action != "list" or self.request.query_params.get("review") == "1":
            ids |= set(reviewable_ids(self.model, user))
        return self.model.objects.filter(pk__in=ids)

    def _listing(self, qs):
        """Liste : publiées seulement, sauf ?mine=1 (toutes les miennes) et ?review=1."""
        params = self.request.query_params
        if params.get("review") == "1":
            return qs.filter(status=Status.PENDING).exclude(author_id=self.request.user.pk).order_by("created_at"), True
        if params.get("mine") == "1":
            return qs.filter(author=self.request.user), True
        return qs.filter(status=Status.PUBLISHED), False

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        from notifs import push

        obj = self.get_object()
        if obj.status != Status.PENDING:
            raise ValidationError({"decision": "Cette publication n'attend pas de validation."})
        data = ReviewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        accept = data.validated_data["decision"] == "accept"
        obj.status = Status.PUBLISHED if accept else Status.REFUSED
        obj.reviewed_by = request.user
        obj.reviewed_at = timezone.now()
        obj.review_note = "" if accept else data.validated_data.get("note", "").strip()
        obj.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note", "updated_at"])
        if accept:
            self.on_published(obj)
        push.schedule_decision(obj, accept)
        note = f" (motif : {obj.review_note})" if obj.review_note else ""
        log.add(request.user, f"a {'accepté' if accept else 'refusé'} {log.describe(obj)}{note}")
        return Response(self.get_serializer(obj).data)

    def on_published(self, obj):
        pass

    def perform_destroy(self, instance):
        if instance.author_id != self.request.user.pk:
            log.add(self.request.user, f"a retiré {log.describe(instance)}")
        super().perform_destroy(instance)

    def log_edit(self, obj):
        if obj.author_id != self.request.user.pk:
            log.add(self.request.user, f"a modifié {log.describe(obj)}")

    def after_save(self, obj, was_status=None):
        from notifs import push

        if obj.status == Status.PENDING and was_status != Status.PENDING:
            push.schedule_review(obj)
        elif obj.status == Status.PUBLISHED and was_status != Status.PUBLISHED:
            self.on_published(obj)


class NewsViewSet(ReviewMixin, viewsets.ModelViewSet):
    """Informations. Liste : épinglées d'abord, puis les plus récentes.
    Filtres : ?pinned=1 (seulement celles épinglées à l'accueil), ?mine=1, ?limit=N.
    Chaque publication envoie une notification push (notifs.push).
    Une info pour des audiences (prom's, boquette) n'est visible que de leurs membres et
    de son auteur, pour toutes les actions (liste, lecture, modification)."""

    serializer_class = NewsSerializer
    permission_classes = [InfoPublisherOrReadOnly]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    model = News

    def get_queryset(self):
        qs = self._base().select_related("author__profile", "boolss__audience").prefetch_related("audiences", "images")
        qs = qs.annotate(
            n_likes=Count("likes", distinct=True),
            i_like=Exists(NewsLike.objects.filter(news=OuterRef("pk"), user_id=self.request.user.pk)),
        )
        if self.action != "list":
            return qs
        params = self.request.query_params
        qs, _ = self._listing(qs)
        if params.get("pinned") == "1":
            qs = qs.pinned()
        now = timezone.now()
        qs = qs.annotate(
            pin_now=Case(When(pinned_until__gt=now, then=Value(True)), default=Value(False), output_field=BooleanField())
        ).order_by("-pin_now", "-created_at")
        limit = params.get("limit")
        if limit and limit.isdigit():
            qs = qs[: int(limit)]
        return qs

    def perform_create(self, serializer):
        self.after_save(serializer.save(author=self.request.user))

    def perform_update(self, serializer):
        from notifs import push

        was_pinned, was_status = serializer.instance.is_pinned, serializer.instance.status
        info = serializer.save()
        self.log_edit(info)
        self.after_save(info, was_status)
        if info.status == Status.PUBLISHED and was_status == Status.PUBLISHED and info.is_pinned and not was_pinned:
            push.schedule(info, push.PIN)

    def on_published(self, info):
        from notifs import push

        push.schedule(info, push.NEW)  # une seule fois par info (notified_at)

    @action(detail=True, methods=["post", "delete"], permission_classes=[IsAuthenticated])
    def like(self, request, pk=None):
        """« J'aime » : POST l'ajoute, DELETE le retire. Pour toute info publiée que ce PG voit."""
        info = self.get_object()
        if info.status != Status.PUBLISHED:
            raise ValidationError({"detail": "Cette info n'est pas publiée."})
        if request.method == "POST":
            NewsLike.objects.get_or_create(news=info, user=request.user)
        else:
            NewsLike.objects.filter(news=info, user=request.user).delete()
        return Response({"likes": info.likes.count(), "liked": request.method == "POST"})


def _day_start(value, name):
    d = parse_date(value)
    if d is None:
        raise ValidationError({name: "Date attendue au format AAAA-MM-JJ."})
    return timezone.make_aware(datetime.combine(d, time.min))


class EventViewSet(ReviewMixin, viewsets.ModelViewSet):
    """Liste des événements. Par défaut : à venir (et en cours aujourd'hui).
    Filtres : ?from=AAAA-MM-JJ&to=AAAA-MM-JJ (to inclus), ?source=kinapp|ecole, ?mine=1.
    La période garde les événements qui la chevauchent : une soirée commencée la veille
    et pas encore finie fait partie de la semaine affichée.
    Comme les infos : un événement pour une boquette n'est vu que de ses membres et de
    son auteur (un Zt qui ne coche rien : lui seul)."""

    serializer_class = EventSerializer
    permission_classes = [EventPermission]
    model = Event

    def get_queryset(self):
        qs = self._base().select_related("author__profile").prefetch_related("audiences")
        if self.action != "list":
            return qs
        params = self.request.query_params
        qs, special = self._listing(qs)
        if special:
            return qs.order_by("-start") if params.get("mine") == "1" else qs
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
        self.after_save(serializer.save(author=self.request.user))

    def perform_update(self, serializer):
        was_status = serializer.instance.status
        event = serializer.save()
        self.log_edit(event)
        self.after_save(event, was_status)

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not obj.editable_in_kinapp:
            raise PermissionDenied("Cet événement vient d'une autre source, il se modifie là-bas.")

    @action(detail=False)
    def next(self, request):
        """Prochain événement, pour la carte de l'accueil."""
        from .audiences import visible_q

        visible = Event.objects.filter(visible_q(request.user)).filter(status=Status.PUBLISHED).values("pk")
        event = Event.objects.filter(pk__in=visible, start__gte=timezone.now()).order_by("start").first()
        return Response(self.get_serializer(event).data if event else None)
