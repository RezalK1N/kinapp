"""Accès à la reconnaissance des visages : liste tenue par les admins."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from content.models import ActionLog
from content.tests import MOCK_USERS, client_for, sync_user

from .faces import allowed
from .models import FaceAccess

URL = "/api/administration/reconnaissance"


@mock.patch("content.audiences.ldap_groups", return_value={"phot_ss": {"pg"}})
class FaceAccessTests(TestCase):
    def setUp(self):
        self.admin = client_for("admin")
        self.pg = sync_user(MOCK_USERS["pg"])

    def test_admins_only(self, _):
        FaceAccess.objects.create(user=self.pg)
        for u in ("pg", "comm", "zikfet"):  # pg est phot'ss, et déjà autorisé
            c = client_for(u)
            self.assertEqual(c.get(URL).status_code, 403, u)
            self.assertEqual(c.post(URL, {"username": u}, format="json").status_code, 403, u)
            self.assertEqual(c.delete(f"{URL}/pg").status_code, 403, u)
        self.assertEqual(FaceAccess.objects.count(), 1)

    def test_add_then_remove(self, _):
        self.assertFalse(allowed(self.pg))
        self.assertFalse(allowed(get_user_model().objects.get(username="admin")))  # un admin non plus
        for login in ("pg", "PG"):  # deux fois : une seule ligne, une seule trace
            rows = self.admin.post(URL, {"username": login}, format="json").json()
        self.assertEqual([r["username"] for r in rows], ["pg"])
        self.assertTrue(rows[0]["by"])
        self.assertTrue(allowed(self.pg))
        self.assertEqual(self.admin.delete(f"{URL}/pg").status_code, 204)
        self.assertFalse(allowed(self.pg))
        self.assertEqual(self.admin.delete(f"{URL}/pg").status_code, 404)
        self.assertEqual(ActionLog.objects.filter(text__contains="reconnaissance faciale").count(), 2)

    def test_unknown_person_refused(self, _):
        for login in ("inconnu", "", None):
            self.assertEqual(self.admin.post(URL, {"username": login}, format="json").status_code, 400)

    def test_deleted_with_profile(self, _):
        FaceAccess.objects.create(user=self.pg)
        self.pg.delete()
        self.assertFalse(FaceAccess.objects.exists())
