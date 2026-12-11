import base64
import io
import os
from datetime import timedelta
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.mock import MOCK_USERS
from content.models import News

from . import push
from .models import PushSubscription


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def vapid_env():
    out = io.StringIO()
    call_command("vapid_keys", stdout=out)
    keys = dict(line.split("=", 1) for line in out.getvalue().splitlines() if line.startswith("VAPID_") and "<" not in line)
    return {**settings.PUSH, **keys, "VAPID_SUBJECT": "mailto:bureau@example.org", "ASYNC": False}


def browser_keys():
    """Clés d'un faux navigateur, comme celles que donne PushManager.subscribe()."""
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {"p256dh": b64(pub), "auth": b64(os.urandom(16))}


def client_for(username):
    c = APIClient()
    user = sync_user(MOCK_USERS[username])
    c.force_authenticate(user)
    return c, user


PUSH_ON = vapid_env()


@override_settings(PUSH=PUSH_ON)
class SubscribeTests(TestCase):
    def test_config_and_subscribe(self):
        c, user = client_for("pg")
        conf = c.get("/api/push/config").json()
        self.assertTrue(conf["enabled"])
        self.assertTrue(conf["public_key"])
        sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": browser_keys()}
        self.assertEqual(c.post("/api/push/subscribe", sub, format="json").status_code, 201)
        self.assertEqual(c.post("/api/push/subscribe", sub, format="json").status_code, 200)
        self.assertEqual(PushSubscription.objects.filter(user=user).count(), 1)
        # Le même appareil, connecté à un autre compte : l'abonnement change de main.
        c2, other = client_for("comm")
        c2.post("/api/push/subscribe", sub, format="json")
        self.assertEqual(PushSubscription.objects.get().user, other)
        self.assertEqual(c2.post("/api/push/unsubscribe", {"endpoint": sub["endpoint"]}, format="json").json()["deleted"], 1)

    def test_only_known_push_services(self):
        c, _ = client_for("pg")
        for endpoint in [
            "http://fcm.googleapis.com/x",  # pas https
            "https://10.0.0.1/x",  # réseau local
            "https://fcm.googleapis.com.evil.example/x",
            "https://user:pw@fcm.googleapis.com/x",
        ]:
            r = c.post("/api/push/subscribe", {"endpoint": endpoint, "keys": browser_keys()}, format="json")
            self.assertEqual(r.status_code, 400, endpoint)
        ok = "https://web.push.apple.com/QGx"
        self.assertEqual(c.post("/api/push/subscribe", {"endpoint": ok, "keys": browser_keys()}, format="json").status_code, 201)

    @override_settings(PUSH={**PUSH_ON, "VAPID_PRIVATE_KEY": ""})
    def test_disabled(self):
        c, _ = client_for("pg")
        self.assertFalse(c.get("/api/push/config").json()["enabled"])
        r = c.post("/api/push/subscribe", {"endpoint": "https://fcm.googleapis.com/x", "keys": browser_keys()}, format="json")
        self.assertEqual(r.status_code, 503)

    def test_notif_level(self):
        c, _ = client_for("pg")
        self.assertEqual(c.get("/api/me").json()["notif_level"], "all")
        self.assertEqual(c.patch("/api/me", {"notif_level": "pinned"}, format="json").json()["notif_level"], "pinned")
        self.assertEqual(c.patch("/api/me", {"notif_level": "beaucoup"}, format="json").status_code, 400)

    def test_deleted_with_profile(self):
        c, user = client_for("pg")
        c.post("/api/push/subscribe", {"endpoint": "https://fcm.googleapis.com/x", "keys": browser_keys()}, format="json")
        c.post("/api/me/delete", {"confirm": True}, format="json")
        self.assertFalse(PushSubscription.objects.exists())


@override_settings(PUSH=PUSH_ON)
class DeliveryTests(TestCase):
    def setUp(self):
        self.users = {}
        for name in ("pg", "comm", "admin", "zikfet"):
            _, u = client_for(name)
            self.users[name] = u
            PushSubscription.objects.create(
                user=u, endpoint=f"https://fcm.googleapis.com/fcm/send/{name}", **browser_keys()
            )
        self.users["pg"].profile.notif_level = "pinned"
        self.users["pg"].profile.save()
        self.users["admin"].profile.notif_level = "none"
        self.users["admin"].profile.save()

    def publish(self, **data):
        c, _ = client_for("comm")
        with mock.patch("pywebpush.webpush") as wp, self.captureOnCommitCallbacks(execute=True):
            r = c.post("/api/news", {"title": "Coupure d'eau", "body": "mardi 9h", **data}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["id"], wp

    def endpoints(self, wp):
        return sorted(call.args[0]["endpoint"].rsplit("/", 1)[1] for call in wp.call_args_list)

    def test_normal_info_goes_to_level_all_except_author(self):
        _, wp = self.publish()
        self.assertEqual(self.endpoints(wp), ["zikfet"])
        data = wp.call_args.args[1]
        self.assertIn('"[Coupure d\'eau]"', data)
        self.assertIn("Camille Martin", data)
        self.assertIn('"important": false', data)

    def test_pinned_info_also_goes_to_level_pinned(self):
        _, wp = self.publish(pinned=True)
        self.assertEqual(self.endpoints(wp), ["pg", "zikfet"])
        self.assertIn("📌", wp.call_args.args[1])
        self.assertEqual(wp.call_args.kwargs["headers"]["Urgency"], "high")

    def test_pin_later_notifies_once_a_day(self):
        nid, _ = self.publish()
        c, _ = client_for("comm")
        with mock.patch("pywebpush.webpush") as wp, self.captureOnCommitCallbacks(execute=True):
            c.patch(f"/api/news/{nid}", {"pinned": True}, format="json")
        self.assertEqual(self.endpoints(wp), ["pg", "zikfet"])
        with mock.patch("pywebpush.webpush") as wp, self.captureOnCommitCallbacks(execute=True):
            c.patch(f"/api/news/{nid}", {"pinned": False}, format="json")
            c.patch(f"/api/news/{nid}", {"pinned": True}, format="json")
        wp.assert_not_called()
        # Une semaine plus tard, l'info a expiré : la renouveler renvoie la notif.
        News.objects.filter(pk=nid).update(
            pinned_until=timezone.now() - timedelta(hours=1), pin_notified_at=timezone.now() - timedelta(days=7)
        )
        with mock.patch("pywebpush.webpush") as wp, self.captureOnCommitCallbacks(execute=True):
            c.patch(f"/api/news/{nid}", {"pinned": True}, format="json")
        self.assertEqual(self.endpoints(wp), ["pg", "zikfet"])

    def test_edit_does_not_renotify(self):
        nid, _ = self.publish()
        c, _ = client_for("comm")
        with mock.patch("pywebpush.webpush") as wp, self.captureOnCommitCallbacks(execute=True):
            c.patch(f"/api/news/{nid}", {"body": "mercredi"}, format="json")
        wp.assert_not_called()
        self.assertIsNone(push.deliver(nid, push.NEW))  # déjà envoyée

    def test_dead_subscription_removed(self):
        from pywebpush import WebPushException

        gone = mock.Mock(status_code=410)
        with mock.patch("pywebpush.webpush", side_effect=WebPushException("gone", response=gone)):
            counts = push.send(PushSubscription.objects.filter(user=self.users["zikfet"]), {"title": "x"})
        self.assertEqual(counts["gone"], 1)
        self.assertFalse(PushSubscription.objects.filter(user=self.users["zikfet"]).exists())

    def test_real_encryption_with_generated_keys(self):
        """Les clés de `vapid_keys` signent et chiffrent vraiment (sans rien envoyer)."""
        from pywebpush import webpush

        import tempfile

        sub = PushSubscription.objects.get(user=self.users["zikfet"])
        here = os.getcwd()
        tmp = tempfile.TemporaryDirectory()
        os.chdir(tmp.name)  # le mode curl de pywebpush écrit un fichier encrypted.data
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, here)
        out = webpush(sub.as_webpush(), '{"title": "x"}', vapid_private_key=PUSH_ON["VAPID_PRIVATE_KEY"],
                      vapid_claims={"sub": PUSH_ON["VAPID_SUBJECT"]}, curl=True)
        self.assertIn("vapid t=", out)

    def test_test_endpoint(self):
        c, _ = client_for("zikfet")
        with mock.patch("pywebpush.webpush") as wp:
            self.assertEqual(c.post("/api/push/test").json()["sent"], 1)
            self.assertEqual(c.post("/api/push/test").status_code, 429)
        self.assertEqual(wp.call_count, 1)


@override_settings(PUSH=PUSH_ON)
class AudienceDeliveryTests(TestCase):
    def test_only_audience_members_are_notified(self):
        users = {}
        for name, proms in (("pg", "225"), ("comm", "226"), ("admin", "225"), ("zikfet", "224")):
            _, u = client_for(name)
            u.profile.custom_proms = proms
            u.profile.save()
            users[name] = u
            PushSubscription.objects.create(user=u, endpoint=f"https://fcm.googleapis.com/fcm/send/{name}", **browser_keys())
        c, _ = client_for("pg")
        with mock.patch("content.audiences.ldap_groups", return_value={"com_int": {"pg"}, "team_cercle": {"zikfet"}}), \
                mock.patch("pywebpush.webpush") as wp, self.captureOnCommitCallbacks(execute=True):
            r = c.post("/api/news", {"title": "225 et Cercle", "audiences": ["225", "cercle"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sent = sorted(call.args[0]["endpoint"].rsplit("/", 1)[1] for call in wp.call_args_list)
        self.assertEqual(sent, ["admin", "zikfet"])  # pas l'auteur, pas la 226
