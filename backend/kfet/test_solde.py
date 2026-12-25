import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.base import Identity
from notifs.models import PushSubscription
from notifs.tests import PUSH_ON, browser_keys

from . import db, solde
from .models import KfetLink
from .tests import make_kfet_schema


@override_settings(PUSH=PUSH_ON)
class LowBalanceTests(TestCase):
    def setUp(self):
        make_kfet_schema()
        cache.clear()
        p = mock.patch.object(db, "TEST_ALIAS", "default")
        p.start()
        self.addCleanup(p.stop)
        self.user = self.pg("jdupont", 10)

    def pg(self, username, fiche, **link):
        user = sync_user(Identity(username))
        KfetLink.objects.update_or_create(user=user, defaults={"kfet_user_id": fiche, **link})
        PushSubscription.objects.create(user=user, endpoint=f"https://fcm.googleapis.com/fcm/send/{username}", **browser_keys())
        return user

    def passage(self, credit=None, fiche=10):
        """Règle le solde puis fait un relevé ; renvoie [(appareil, contenu)]."""
        if credit is not None:
            with connection.cursor() as cur:
                cur.execute("UPDATE users SET credit = %s WHERE id = %s", [credit, fiche])
        with mock.patch("pywebpush.webpush") as wp:
            solde.check()
        return [(c.args[0]["endpoint"].rsplit("/", 1)[1], json.loads(c.args[1])) for c in wp.call_args_list]

    def test_once_per_crossing(self):
        self.assertEqual(self.passage(12.5), [])
        self.assertEqual(self.passage(1), [])  # 1 € pile n'est pas « moins de 1 € »
        (device, data), = self.passage(0.8)
        self.assertEqual(device, "jdupont")
        self.assertEqual((data["title"], data["url"]), ("Solde K'fet : 0,80 €", "/kfet"))
        self.assertEqual(self.passage(0.3), [])  # toujours sous le seuil
        self.assertEqual(self.passage(-2), [])
        self.assertEqual(self.passage(20), [])  # recharge : réarmé
        self.assertEqual(self.passage(-0.5)[0][1]["title"], "Solde K'fet : -0,50 €")

    def test_first_pass_is_silent(self):
        self.assertEqual(self.passage(0.2), [])
        self.assertIs(KfetLink.objects.get(user=self.user).balance_low, True)

    def test_settings_respected_without_late_notification(self):
        profile = self.user.profile
        for field, off, on in (("notif_balance", False, True), ("notif_level", "none", "pinned")):
            self.passage(5)
            setattr(profile, field, off)
            profile.save()
            self.assertEqual(self.passage(0.5), [], field)
            setattr(profile, field, on)
            profile.save()
            self.assertEqual(self.passage(0.4), [], field)  # réactivé : pas de vieux franchissement
            self.passage(5)
            self.assertEqual(len(self.passage(0.5)), 1, field)

    def test_only_linked_active_and_existing(self):
        self.pg("attente", 13, status=KfetLink.PENDING)
        self.pg("supprime", 14)  # fiche Kfet deleted = 1
        inactive = self.pg("parti", 11)
        get_user_model().objects.filter(pk=inactive.pk).update(is_active=False)
        with connection.cursor() as cur:
            cur.execute("UPDATE users SET credit = 9")
        self.passage()
        with connection.cursor() as cur:
            cur.execute("UPDATE users SET credit = 0")
        self.assertEqual([d for d, _ in self.passage()], ["jdupont"])

    def test_two_accounts_on_same_fiche(self):
        self.pg("double", 10)
        self.passage(3)
        self.assertEqual(sorted(d for d, _ in self.passage(0)), ["double", "jdupont"])

    def test_concurrent_pass_does_not_notify_twice(self):
        self.passage(3)
        real = solde._balances

        def other_pass_first(ids):
            KfetLink.objects.update(balance_low=True)  # l'autre passage vient de le marquer
            return real(ids)

        with mock.patch.object(solde, "_balances", other_pass_first):
            self.assertEqual(self.passage(0), [])

    def test_kfet_down_keeps_state(self):
        self.passage(3)
        with mock.patch.object(db, "fetch", side_effect=db.KfetUnavailable), self.assertRaises(db.KfetUnavailable):
            solde.check()
        self.assertEqual(len(self.passage(0)), 1)

    def test_profile_api(self):
        c = APIClient()
        c.force_authenticate(self.user)
        me = c.get("/api/me").json()
        self.assertEqual((me["notif_balance"], me["low_balance"]), (True, "1"))
        self.assertFalse(c.patch("/api/me", {"notif_balance": False}, format="json").json()["notif_balance"])
        self.assertEqual(c.patch("/api/me", {"notif_balance": "non"}, format="json").status_code, 400)
