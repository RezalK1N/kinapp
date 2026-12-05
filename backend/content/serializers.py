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


class NewsSerializer(serializers.ModelSerializer):
    """Une information. `pinned` (lecture) = épinglée à l'accueil en ce moment.
    En écriture : `pinned: true` épingle (ou renouvelle) pour PIN_MAX_DAYS jours, ou jusqu'à
    `pinned_until` s'il est donné (dans la limite) ; `pinned: false` désépingle."""

    author = AuthorField(read_only=True)
    pinned = serializers.BooleanField(required=False)
    pinned_until = serializers.DateTimeField(required=False, allow_null=True)
    can_edit = serializers.SerializerMethodField()
    remove_image = serializers.BooleanField(write_only=True, required=False)

    class Meta:
        model = News
        fields = [
            "id", "title", "body", "image", "pinned", "pinned_until", "author", "created_at", "updated_at",
            "can_edit", "remove_image",
        ]
        read_only_fields = ["author", "created_at", "updated_at"]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["pinned"] = obj.is_pinned
        if not obj.is_pinned:
            data["pinned_until"] = None
        return data

    def get_can_edit(self, obj):
        from accounts import roles as R

        user = self.context["request"].user
        return R.is_admin(user) or (R.can_post_info(user) and obj.author_id == user.id)

    def validate(self, attrs):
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


class EventSerializer(serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = [
            "id", "source", "title", "description", "location", "start", "end",
            "author", "created_at", "updated_at", "can_edit",
        ]
        read_only_fields = ["source", "author", "created_at", "updated_at"]

    def get_can_edit(self, obj):
        from accounts import roles as R

        if not obj.editable_in_kinapp:
            return False
        user = self.context["request"].user
        return R.is_admin(user) or (R.can_publish(user) and obj.author_id == user.id)

    def validate(self, attrs):
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end": "La fin doit être après le début."})
        return attrs
