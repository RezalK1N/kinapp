from rest_framework import serializers

from .models import Event, News


class AuthorField(serializers.Field):
    def to_representation(self, user):
        if user is None:
            return None
        from accounts.roles import display_name

        profile = getattr(user, "profile", None)
        return {"username": user.get_username(), "bucque": profile.effective_bucque if profile else "", "name": display_name(user)}


class NewsSerializer(serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    can_edit = serializers.SerializerMethodField()
    remove_image = serializers.BooleanField(write_only=True, required=False)

    class Meta:
        model = News
        fields = ["id", "title", "body", "image", "pinned", "author", "created_at", "updated_at", "can_edit", "remove_image"]
        read_only_fields = ["author", "created_at", "updated_at"]

    def get_can_edit(self, obj):
        from accounts import roles as R

        user = self.context["request"].user
        return R.is_admin(user) or (R.can_publish(user) and obj.author_id == user.id)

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
