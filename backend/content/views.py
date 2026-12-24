from datetime import datetime, time, timedelta
from unicodedata import normalize

from django.db.models import BooleanField, Case, Count, Exists, OuterRef, Q, Value, When
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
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


def plain(text) -> str:
    """Sans accents ni majuscules, pour chercher."""
    return normalize("NFD", str(text or "")).encode("ascii", "ignore").decode().casefold()


def search(qs, model, params):
    """`?q=mots` (titre, texte, lieu, auteur, tags, canaux ; tous les mots, sans accents) et
    `?tag=clé,clé` (au moins un des tags)."""
    if keys := [k for k in params.get("tag", "").split(",") if k]:
        qs = qs.filter(pk__in=model.objects.filter(tags__key__in=keys).values("pk"))
    if words := plain(params.get("q", ""))[:177].split():
        from notifs.push import author_line

        ids = []
        rows = model.objects.filter(pk__in=qs.values("pk")).select_related("author__profile")
        for o in rows.prefetch_related("tags__audience", "audiences"):
            text = [o.title, getattr(o, "body", ""), getattr(o, "description", ""), getattr(o, "location", ""),
                    author_line(o.author), *(t.name for t in o.tags.all()), *(a.label for a in o.audiences.all())]
            hay = plain("\n".join(text))
            if all(w in hay for w in words):
                ids.append(o.pk)
        qs = qs.filter(pk__in=ids)
    return qs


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
    Filtres : ?pinned=1 (seulement celles épinglées à l'accueil), ?mine=1, ?limit=N,
    ?q=mots, ?tag=clé,clé.
    Chaque publication envoie une notification push (notifs.push).
    Une info pour des audiences (prom's, boquette) n'est visible que de leurs membres et
    de son auteur, pour toutes les actions (liste, lecture, modification)."""

    serializer_class = NewsSerializer
    permission_classes = [InfoPublisherOrReadOnly]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    model = News

    def get_queryset(self):
        qs = self._base().select_related("author__profile", "boolss__audience").prefetch_related(
            "audiences", "images", "documents", "tags__audience"
        )
        qs = qs.annotate(
            n_likes=Count("likes", distinct=True),
            i_like=Exists(NewsLike.objects.filter(news=OuterRef("pk"), user_id=self.request.user.pk)),
        )
        if self.action != "list":
            return qs
        params = self.request.query_params
        qs, _ = self._listing(qs)
        qs = search(qs, News, params)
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

    @action(detail=True, url_path=r"documents/(?P<doc>\d+)")
    def document(self, request, pk=None, doc=None):
        """Un PDF joint, pour qui voit l'info. `?dl=1` : à enregistrer plutôt qu'à ouvrir."""
        from . import documents

        found = self.get_object().documents.filter(pk=doc).first()
        if found is None:
            raise NotFound("Document introuvable.")
        return documents.response(found, request.query_params.get("dl") == "1")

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
    Filtres : ?from=AAAA-MM-JJ&to=AAAA-MM-JJ (to inclus), ?source=kinapp|ecole, ?mine=1,
    ?q=mots, ?tag=clé,clé.
    La période garde les événements qui la chevauchent : une soirée commencée la veille
    et pas encore finie fait partie de la semaine affichée.
    Comme les infos : un événement pour une boquette n'est vu que de ses membres et de
    son auteur (un Zt qui ne coche rien : lui seul)."""

    serializer_class = EventSerializer
    permission_classes = [EventPermission]
    model = Event

    def get_queryset(self):
        qs = self._base().select_related("author__profile").prefetch_related("audiences", "tags__audience")
        if self.action != "list":
            return qs
        params = self.request.query_params
        qs, special = self._listing(qs)
        qs = search(qs, Event, params)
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
