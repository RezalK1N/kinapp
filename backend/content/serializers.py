from django.db import models
from rest_framework import serializers

from .models import Bool, Event, News, NewsDocument, NewsImage


class AuthorField(serializers.Field):
    def to_representation(self, user):
        if user is None:
            return None
        from accounts.roles import display_name
        from notifs.push import author_line

        profile = getattr(user, "profile", None)
        return {
            "username": user.get_username(),
            "bucque": profile.effective_bucque if profile else "",
            "fams": profile.effective_fams if profile else "",
            "first_name": profile.effective_first_name if profile else user.first_name,
            "last_name": profile.effective_last_name if profile else user.last_name,
            "name": display_name(user),
            "line": author_line(user),  # Bucque Nom fam's
            "proms": profile.effective_proms if profile else "",
            "avatar": profile.avatar.url if profile and profile.avatar else None,
        }


class OptionalBooleanField(serializers.BooleanField):
    """En multipart, une case absente vaut « non fournie » (et pas False comme une case
    HTML décochée) : sinon un PG qui ne peut pas épingler se voyait refuser toute info."""

    default_empty_html = serializers.empty


class AudiencesMixin:
    """Case « Publier pour » et validation, communes aux infos et aux événements.

    Écriture : `audiences` = clés cochées (« 225 », « elec »), ou « tous » pour tout le monde.
    Rien de coché = tout le monde pour qui en a le droit, sinon l'auteur seul (`only_author`) :
    un Zt qui ne coche rien publie pour lui-même. Un canal où l'auteur a seulement le droit
    « proposer » met la publication en attente (`status = pending`) jusqu'à ce qu'un valideur
    l'accepte (content.rights). Lecture : `[{key,label}]`, `only_author`, `status`,
    `review_note`, `pending_for` (canaux qui attendent une validation)."""

    def audiences_repr(self, obj, data):
        from . import tags
        from .models import Status

        data["tags"] = [tags.as_json(t) for t in obj.tags.all()]
        data["audiences"] = [{"key": a.key, "label": a.label, "kind": a.kind} for a in obj.audiences.all()]
        data["only_author"] = obj.only_author
        data["status"] = obj.status
        data["review_note"] = obj.review_note if obj.status == Status.REFUSED else ""
        data["pending_for"] = []
        data["can_review"] = False
        data["requested_by"] = ""
        if obj.status == Status.PENDING:
            from .rights import ALL, can_review, needs_review_for, requested_by

            labels = {a.pk: a.label for a in obj.audiences.all()}
            data["pending_for"] = [
                "Tout le monde" if k == ALL else labels.get(k, "?") for k in needs_review_for(obj.author, obj)
            ]
            data["can_review"] = can_review(self.context["request"].user, obj)
            # Bucque (sinon nom) de qui propose et association au nom de laquelle il le fait.
            data["requested_by"] = requested_by(obj.author, obj)
        return data

    def get_can_edit(self, obj):
        from .permissions import can_edit, can_post
        from .rights import kind_of

        user = self.context["request"].user
        if not getattr(obj, "editable_in_kinapp", True) or not user.is_authenticated:
            return False
        if obj.author_id == user.id and not can_post(user, kind_of(obj)) and not obj.only_author:
            return False  # ancien publieur qui n'a plus de droit
        return can_edit(user, obj)

    def _validate_tags(self, attrs):
        """`tags` = clés (« soiree », « asso-elec »). Une nouvelle publication sans tag, pour des
        associations seulement, prend les leurs."""
        from . import tags
        from .models import Audience

        if "tags" in attrs:
            attrs["tags"] = tags.resolve(attrs["tags"])
        elif self.instance is None:
            groups = [a for a in attrs.get("audiences", []) if a.kind == Audience.Kind.GROUP]
            attrs["tags"] = [tags.for_association(a) for a in groups[: tags.MAX_PER_POST]]

    def _validate_audiences(self, attrs):
        """Remplace les clés par les canaux, vérifie le droit d'y publier ou d'y proposer et
        décide de l'état. Un canal déjà sur la publication peut rester (un admin qui corrige
        une faute)."""
        from accounts import roles as R

        from .models import Audience, Level, Status
        from .rights import EVERYONE_KEY, can_moderate, rights_for

        ME_KEY = "moi"  # « moi seul » : visible par l'auteur uniquement, même pour qui peut publier pour tous

        user = self.context["request"].user
        rights = rights_for(user)
        kind = self.Meta.model._meta.model_name  # « news » ou « event » (rights.KINDS)
        inst = self.instance
        is_author = inst is None or inst.author_id == user.pk
        needs = None  # None = canaux inchangés
        if "audiences" not in attrs:
            if inst is None:
                attrs["only_author"] = rights.everyone_level(kind) < Level.PUBLISH
                needs = False
        else:
            keys = {k.strip() for k in attrs["audiences"] if k and k.strip()}
            me_only = ME_KEY in keys
            keys.discard(ME_KEY)
            everyone = EVERYONE_KEY in keys
            keys.discard(EVERYONE_KEY)
            if me_only and (everyone or keys):
                raise serializers.ValidationError({"audiences": "« Moi seul » ne se combine pas avec d'autres canaux."})
            if everyone and keys:
                raise serializers.ValidationError({"audiences": "Tout le monde ou des canaux précis, pas les deux."})
            found = {a.key: a for a in Audience.objects.filter(key__in=keys)}
            unknown = keys - found.keys()
            if unknown:
                raise serializers.ValidationError({"audiences": f"Canal inconnu : {', '.join(sorted(unknown))}."})
            current = set(inst.audiences.values_list("key", flat=True)) if inst else set()
            if len({a.kind for a in found.values()}) > 1 and keys != current:
                raise serializers.ValidationError(
                    {"audiences": "Des prom's ou des boquettes, pas les deux : fais deux publications."}
                )
            was_public = inst is not None and not current and not inst.only_author
            recheck_all = inst is not None and is_author and inst.status != Status.PUBLISHED
            if me_only:
                attrs["only_author"] = True
                needs = False
            elif everyone:
                level = rights.everyone_level(kind)
                if level < Level.PROPOSE and not was_public:
                    raise serializers.ValidationError({"audiences": "Tu ne peux pas publier pour tout le monde."})
                attrs["only_author"] = False
                needs = level < Level.PUBLISH and (recheck_all or not was_public)
            elif not found:
                public_kept = was_public and (R.is_admin(user) or can_moderate(user, inst))
                attrs["only_author"] = not (rights.everyone_level(kind) >= Level.PUBLISH or public_kept)
                needs = False
            else:
                new = [a for k, a in found.items() if k not in current]
                refused = [a.label for a in new if not (a.active and rights.level(a, kind) >= Level.PROPOSE)]
                if refused:
                    raise serializers.ValidationError({"audiences": f"Tu ne peux pas publier pour : {', '.join(refused)}."})
                checked = list(found.values()) if recheck_all else new
                needs = any(rights.level(a, kind) < Level.PUBLISH for a in checked)
                attrs["only_author"] = False
            attrs["audiences"] = list(found.values())
        attrs.pop("status", None)
        if not is_author:
            return  # un valideur ou un admin qui corrige ne change pas l'état
        if inst is None:
            attrs["status"] = Status.PENDING if needs else Status.PUBLISHED
        elif needs or (needs is None and inst.status == Status.REFUSED):
            attrs["status"] = Status.PENDING  # proposée de nouveau
        elif needs is False and inst.status != Status.PUBLISHED:
            attrs["status"] = Status.PUBLISHED  # plus aucun canal à faire valider
        if attrs.get("status") == Status.PENDING:
            attrs.update(reviewed_by=None, reviewed_at=None, review_note="")


class ReviewSerializer(serializers.Serializer):
    """Décision d'un valideur sur une proposition."""

    decision = serializers.ChoiceField(choices=["accept", "refuse"])
    note = serializers.CharField(max_length=377, required=False, allow_blank=True)


def _tags_field():
    return serializers.ListField(
        child=serializers.CharField(allow_blank=True, max_length=60), write_only=True, required=False
    )


def _audiences_field():
    # Vide ou absent = tout le monde (ou l'auteur seul). En multipart, `audiences=` vaut « rien ».
    return serializers.ListField(
        child=serializers.CharField(allow_blank=True, max_length=46), write_only=True, required=False
    )


class NewsSerializer(AudiencesMixin, serializers.ModelSerializer):
    """Une information. `pinned` (lecture) = épinglée à l'accueil en ce moment.
    En écriture : `pinned: true` épingle (ou renouvelle) pour PIN_MAX_DAYS jours, ou jusqu'à
    `pinned_until` s'il est donné (dans la limite) ; `pinned: false` désépingle."""

    author = AuthorField(read_only=True)
    pinned = OptionalBooleanField(required=False)
    pinned_until = serializers.DateTimeField(required=False, allow_null=True)
    can_edit = serializers.SerializerMethodField()
    # Photos (10 max) : `images` = nouvelles photos, ajoutées à la suite ; `remove_images` =
    # ids des photos à retirer ; `remove_image: true` (ancien formulaire) = toutes les retirer.
    images = serializers.ListField(child=serializers.FileField(), write_only=True, required=False)
    remove_images = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    remove_image = serializers.BooleanField(write_only=True, required=False)
    audiences = _audiences_field()
    tags = _tags_field()
    # PDF joints : `documents` = nouveaux fichiers, `remove_documents` = ids à retirer.
    documents = serializers.ListField(child=serializers.FileField(), write_only=True, required=False)
    remove_documents = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    # Certification à côté du nom : un bool'ss accepté de l'auteur, ou rien.
    boolss = serializers.PrimaryKeyRelatedField(
        queryset=Bool.objects.filter(state=Bool.State.ACCEPTED), required=False, allow_null=True
    )

    class Meta:
        model = News
        fields = [
            "id", "title", "body", "images", "pinned", "pinned_until", "author", "created_at", "updated_at",
            "can_edit", "remove_images", "remove_image", "audiences", "boolss", "tags", "documents", "remove_documents",
        ]
        read_only_fields = ["author", "created_at", "updated_at"]

    def to_representation(self, obj):
        data = self.audiences_repr(obj, super().to_representation(obj))
        request = self.context.get("request")
        pics = [
            {
                "id": p.id,
                "url": request.build_absolute_uri(p.image.url) if request else p.image.url,
                "width": p.width,
                "height": p.height,
            }
            for p in obj.images.all()
        ]
        data["images"] = pics
        data["image"] = pics[0]["url"] if pics else None  # première photo (anciens clients)
        data["documents"] = [
            {"id": d.id, "name": d.name, "size": d.size, "url": f"/api/news/{obj.pk}/documents/{d.id}"}
            for d in obj.documents.all()
        ]
        data["pinned"] = obj.is_pinned
        if not obj.is_pinned:
            data["pinned_until"] = None
        from .bools import as_json

        shown = obj.boolss
        data["boolss"] = as_json(shown) if shown and shown.state == Bool.State.ACCEPTED else None
        user = self.context["request"].user
        # Annotés par la vue ; recalculés pour une info qui vient d'être enregistrée.
        data["likes"] = obj.n_likes if hasattr(obj, "n_likes") else obj.likes.count()
        data["liked"] = obj.i_like if hasattr(obj, "i_like") else obj.likes.filter(user_id=user.pk).exists()
        return data

    def validate_boolss(self, value):
        author_id = self.instance.author_id if self.instance else self.context["request"].user.pk
        if value is not None and value.user_id != author_id:
            raise serializers.ValidationError("Ce bool'ss n'est pas à l'auteur de l'info.")
        return value

    def validate(self, attrs):
        self._validate_audiences(attrs)
        self._validate_tags(attrs)
        self._validate_documents(attrs)
        self._validate_images(attrs)
        return self._validate_pin(attrs)

    def _validate_images(self, attrs):
        """Compresse les nouvelles photos dès la validation : une photo illisible refuse
        toute la publication (400) avant que rien ne soit enregistré."""
        from django.core.exceptions import ValidationError as DjangoValidationError

        from . import images as I

        files = attrs.pop("images", None) or []
        current = list(self.instance.images.values_list("id", flat=True)) if self.instance else []
        if attrs.pop("remove_image", False):
            remove = set(current)
        else:
            remove = set(attrs.pop("remove_images", None) or []) & set(current)
        attrs.pop("remove_images", None)
        top = I.conf("IMAGES_MAX")
        if len(current) - len(remove) + len(files) > top:
            raise serializers.ValidationError({"images": f"{top} photos maximum par info."})
        done = []
        try:
            for f in files:
                I.check_size(f)
                done.append(I.compress(f))
        except DjangoValidationError as e:
            raise serializers.ValidationError({"images": e.messages})
        finally:
            for f in files:
                f.close()  # l'original (mémoire ou fichier temporaire) n'est jamais gardé
        attrs["_new_images"] = done
        attrs["_remove_images"] = remove
        return attrs

    def _validate_documents(self, attrs):
        from django.core.exceptions import ValidationError as DjangoValidationError

        from . import documents as D

        files = attrs.pop("documents", None) or []
        current = set(self.instance.documents.values_list("id", flat=True)) if self.instance else set()
        remove = set(attrs.pop("remove_documents", None) or []) & current
        top = D.conf("DOCS_MAX")
        if len(current) - len(remove) + len(files) > top:
            raise serializers.ValidationError({"documents": f"{top} PDF maximum par info."})
        try:
            attrs["_new_documents"] = [(D.check(f), f) for f in files]
        except DjangoValidationError as e:
            raise serializers.ValidationError({"documents": e.messages})
        attrs["_remove_documents"] = remove

    def _save_documents(self, news, new, remove):
        from . import documents as D

        for doc in news.documents.filter(id__in=remove):
            doc.delete()  # le fichier part avec (signal post_delete)
        last = news.documents.aggregate(m=models.Max("order"))["m"]
        start = 0 if last is None else last + 1
        for i, (name, f) in enumerate(new):
            doc = NewsDocument(news=news, name=name, size=f.size, order=start + i)
            doc.file.save(D.new_basename(), f, save=False)
            doc.save()

    def _save_images(self, news, new, remove):
        from django.core.files.base import ContentFile

        from . import images as I

        for pic in news.images.filter(id__in=remove):
            pic.delete()  # le fichier part avec (signal post_delete)
        last = news.images.aggregate(m=models.Max("order"))["m"]
        start = 0 if last is None else last + 1
        for i, (data, w, h) in enumerate(new):
            pic = NewsImage(news=news, width=w, height=h, order=start + i)
            pic.image.save(I.new_basename(), ContentFile(data), save=False)
            pic.save()

    def _validate_pin(self, attrs):
        from datetime import timedelta

        from django.conf import settings
        from django.utils import timezone

        from accounts import roles as R

        pinned = attrs.pop("pinned", None)
        until = attrs.pop("pinned_until", None) if "pinned_until" in attrs else None
        touched = pinned is not None or until is not None
        if not touched:
            return attrs
        if not R.can_pin_info(self.context["request"].user):
            raise serializers.ValidationError({"pinned": "Tu ne peux pas épingler d'info à l'accueil."})
        if pinned is False:
            attrs["pinned_until"] = None
            return attrs
        now = timezone.now()
        days = settings.KINAPP_INFOS["PIN_MAX_DAYS"]
        limit = now + timedelta(days=days)
        if until is None:
            until = limit
        elif until <= now:
            raise serializers.ValidationError({"pinned_until": "La date de fin doit être dans le futur."})
        elif until > limit + timedelta(minutes=5):
            raise serializers.ValidationError(
                {"pinned_until": f"{days} jours maximum (on peut renouveler ensuite)."}
            )
        attrs["pinned_until"] = min(until, limit)
        return attrs

    def update(self, instance, validated_data):
        new = validated_data.pop("_new_images", [])
        remove = validated_data.pop("_remove_images", set())
        docs = validated_data.pop("_new_documents", []), validated_data.pop("_remove_documents", set())
        instance = super().update(instance, validated_data)
        self._save_images(instance, new, remove)
        self._save_documents(instance, *docs)
        instance._prefetched_objects_cache = {}  # relire photos, PDF, tags et canaux
        return instance

    def create(self, validated_data):
        new = validated_data.pop("_new_images", [])
        validated_data.pop("_remove_images", None)
        docs = validated_data.pop("_new_documents", []), validated_data.pop("_remove_documents", set())
        instance = super().create(validated_data)
        self._save_images(instance, new, set())
        self._save_documents(instance, *docs)
        return instance


class EventSerializer(AudiencesMixin, serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    can_edit = serializers.SerializerMethodField()
    audiences = _audiences_field()
    tags = _tags_field()

    class Meta:
        model = Event
        fields = [
            "id", "source", "title", "description", "location", "start", "end",
            "author", "created_at", "updated_at", "can_edit", "audiences", "tags",
        ]
        read_only_fields = ["source", "author", "created_at", "updated_at"]

    def to_representation(self, obj):
        return self.audiences_repr(obj, super().to_representation(obj))

    def validate(self, attrs):
        self._validate_audiences(attrs)
        self._validate_tags(attrs)
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end": "La fin doit être après le début."})
        return attrs
