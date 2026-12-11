from django.db import models
from rest_framework import serializers

from .models import Event, News, NewsImage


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
            "first_name": user.first_name,
            "last_name": user.last_name,
            "name": display_name(user),
            "line": author_line(user),  # Prénom Nom "Bucque Fams"
        }


class OptionalBooleanField(serializers.BooleanField):
    """En multipart, une case absente vaut « non fournie » (et pas False comme une case
    HTML décochée) : sinon un PG qui ne peut pas épingler se voyait refuser toute info."""

    default_empty_html = serializers.empty


class AudiencesMixin:
    """Case « Publier pour », commune aux infos et aux événements.
    Écriture : `audiences` = clés cochées (« 225 », « elec »). Rien de coché = tout le monde
    pour qui en a le droit (`everyone_right`), sinon l'auteur seul (`only_author`) : un Zt qui
    ne coche pas sa boquette publie pour lui-même. Lecture : `[{key,label}]` + `only_author`."""

    def everyone_right(self, user) -> bool:
        raise NotImplementedError

    def audiences_repr(self, obj, data):
        data["audiences"] = [{"key": a.key, "label": a.label} for a in obj.audiences.all()]
        data["only_author"] = obj.only_author
        return data

    def _validate_audiences(self, attrs):
        """Remplace les clés par les audiences, en vérifiant le droit d'y publier.
        Une audience déjà sur la publication peut rester (un admin qui corrige une faute)."""
        from accounts import roles as R

        from . import audiences as A
        from .models import Audience

        user = self.context["request"].user
        everyone = self.everyone_right(user)
        if "audiences" not in attrs:
            if self.instance is None and not everyone:
                attrs["only_author"] = True
            return
        keys = {k.strip() for k in attrs["audiences"] if k and k.strip()}
        found = {a.key: a for a in Audience.objects.filter(key__in=keys)}
        unknown = keys - found.keys()
        if unknown:
            raise serializers.ValidationError({"audiences": f"Audience inconnue : {', '.join(sorted(unknown))}."})
        current = set(self.instance.audiences.values_list("key", flat=True)) if self.instance else set()
        if not found:
            public_kept = (
                self.instance is not None and not current and not self.instance.only_author and R.is_admin(user)
            )
            attrs["only_author"] = not (everyone or public_kept)
        else:
            groups = A.user_groups(user)
            refused = [
                a.label for k, a in found.items()
                if k not in current and not (a.active and A.can_publish_to(user, a, groups))
            ]
            if refused:
                raise serializers.ValidationError({"audiences": f"Tu ne peux pas publier pour : {', '.join(refused)}."})
            attrs["only_author"] = False
        attrs["audiences"] = list(found.values())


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

    class Meta:
        model = News
        fields = [
            "id", "title", "body", "images", "pinned", "pinned_until", "author", "created_at", "updated_at",
            "can_edit", "remove_images", "remove_image", "audiences",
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
        data["pinned"] = obj.is_pinned
        if not obj.is_pinned:
            data["pinned_until"] = None
        return data

    def get_can_edit(self, obj):
        from accounts import roles as R

        user = self.context["request"].user
        if R.is_admin(user):
            return True
        if obj.author_id != user.id:
            return False
        from .permissions import can_post_any_info

        return can_post_any_info(user)

    def everyone_right(self, user):
        from accounts import roles as R

        return R.can_post_info(user)

    def validate(self, attrs):
        self._validate_audiences(attrs)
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
        instance = super().update(instance, validated_data)
        self._save_images(instance, new, remove)
        return instance

    def create(self, validated_data):
        new = validated_data.pop("_new_images", [])
        validated_data.pop("_remove_images", None)
        instance = super().create(validated_data)
        self._save_images(instance, new, set())
        return instance


class EventSerializer(AudiencesMixin, serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    can_edit = serializers.SerializerMethodField()
    audiences = _audiences_field()

    class Meta:
        model = Event
        fields = [
            "id", "source", "title", "description", "location", "start", "end",
            "author", "created_at", "updated_at", "can_edit", "audiences",
        ]
        read_only_fields = ["source", "author", "created_at", "updated_at"]

    def get_can_edit(self, obj):
        from accounts import roles as R

        if not obj.editable_in_kinapp:
            return False
        user = self.context["request"].user
        if R.is_admin(user):
            return True
        from .permissions import can_post_any_event

        return obj.author_id == user.id and can_post_any_event(user)

    def everyone_right(self, user):
        from accounts import roles as R

        return R.can_publish(user)

    def to_representation(self, obj):
        return self.audiences_repr(obj, super().to_representation(obj))

    def validate(self, attrs):
        self._validate_audiences(attrs)
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end": "La fin doit être après le début."})
        return attrs
