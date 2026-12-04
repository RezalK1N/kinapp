from django.conf import settings
from django.db import models


class News(models.Model):
    title = models.CharField("titre", max_length=177)
    body = models.TextField("texte", blank=True)
    image = models.ImageField(upload_to="news/%Y/%m/", blank=True)
    pinned = models.BooleanField("épinglée", default=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="news")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pinned", "-created_at"]
        verbose_name = "actu"
        verbose_name_plural = "actus"

    def __str__(self):
        return self.title


class Event(models.Model):
    title = models.CharField("titre", max_length=177)
    description = models.TextField(blank=True)
    location = models.CharField("lieu", max_length=177, blank=True)
    start = models.DateTimeField("début")
    end = models.DateTimeField("fin", null=True, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="events")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start"]
        verbose_name = "événement"
        indexes = [models.Index(fields=["start"])]

    def __str__(self):
        return self.title
