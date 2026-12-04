from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient
from django.test import TestCase

from accounts.backends import sync_user
from accounts.providers.mock import MOCK_USERS

from .models import Event, News


def client_for(username):
    c = APIClient()
    c.force_authenticate(sync_user(MOCK_USERS[username]))
    return c


class NewsPermissionTests(TestCase):
    def test_resident_reads_but_cannot_publish(self):
        News.objects.create(title="Coupure wifi")
        c = client_for("pg")
        self.assertEqual(len(c.get("/api/news").json()), 1)
        self.assertEqual(c.post("/api/news", {"title": "x"}, format="json").status_code, 403)

    def test_comm_publishes_and_edits_own(self):
        c = client_for("comm")
        r = c.post("/api/news", {"title": "Fin'ss du BDE", "body": "samedi", "pinned": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["can_edit"])
        nid = r.json()["id"]
        self.assertEqual(c.patch(f"/api/news/{nid}", {"title": "Fin'ss !"}, format="json").status_code, 200)

    def test_comm_cannot_edit_others_but_admin_can(self):
        other = sync_user(MOCK_USERS["admin"])
        n = News.objects.create(title="Rézal", author=other)
        self.assertEqual(client_for("comm").delete(f"/api/news/{n.id}").status_code, 403)
        n2 = News.objects.create(title="Comm", author=sync_user(MOCK_USERS["comm"]))
        self.assertEqual(client_for("admin").delete(f"/api/news/{n2.id}").status_code, 204)

    def test_pinned_first(self):
        News.objects.create(title="vieille épinglée", pinned=True)
        News.objects.create(title="récente")
        titles = [n["title"] for n in client_for("pg").get("/api/news").json()]
        self.assertEqual(titles[0], "vieille épinglée")


class EventTests(TestCase):
    def test_list_upcoming_and_range(self):
        now = timezone.now()
        Event.objects.create(title="passé", start=now - timedelta(days=3))
        Event.objects.create(title="bientôt", start=now + timedelta(days=1))
        Event.objects.create(title="loin", start=now + timedelta(days=40))
        c = client_for("pg")
        self.assertEqual([e["title"] for e in c.get("/api/events").json()], ["bientôt", "loin"])
        to = (timezone.localdate() + timedelta(days=7)).isoformat()
        self.assertEqual([e["title"] for e in c.get(f"/api/events?to={to}").json()], ["bientôt"])
        self.assertEqual(c.get("/api/events/next").json()["title"], "bientôt")
        self.assertEqual(c.get("/api/events?from=pas-une-date").status_code, 400)

    def test_end_before_start_rejected(self):
        start = timezone.now() + timedelta(days=1)
        r = client_for("comm").post(
            "/api/events", {"title": "AG", "start": start.isoformat(), "end": (start - timedelta(hours=1)).isoformat()}, format="json"
        )
        self.assertEqual(r.status_code, 400)
