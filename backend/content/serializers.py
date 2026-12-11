from rest_framework import serializers

from .models import Event, News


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
    remove_image = serializers.BooleanField(write_only=True, required=False)
    audiences = _audiences_field()

    class Meta:
        model = News
        fields = [
            "id", "title", "body", "image", "pinned", "pinned_until", "author", "created_at", "updated_at",
            "can_edit", "remove_image", "audiences",
        ]
        read_only_fields = ["author", "created_at", "updated_at"]

    def to_representation(self, obj):
        data = self.audiences_repr(obj, super().to_representation(obj))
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
        return self._validate_pin(attrs)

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

    def validate_image(self, image):
        if image and image.size > 4_600_000:
            raise serializers.ValidationError("Image trop lourde (4,6 Mo max).")
        return image

    def update(self, instance, validated_data):
        if validated_data.pop("remove_image", False):
            instance.image.delete(save=False)
            instance.image = None
        return super().update(instance, validated_data)

    def create(self, validated_data):
        validated_data.pop("remove_image", None)
        return super().create(validated_data)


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
