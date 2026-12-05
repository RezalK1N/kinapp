from django.test import TestCase
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.mock import MOCK_USERS


class ServicesTests(TestCase):
    def names(self, username):
        c = APIClient()
        c.force_authenticate(sync_user(MOCK_USERS[username]))
        return [s["name"] for s in c.get("/api/services").json()]

    def test_son_kin_only_with_role(self):
        self.assertNotIn("son.kin", self.names("pg"))
        self.assertNotIn("son.kin", self.names("comm"))
        self.assertIn("son.kin", self.names("zikfet"))
        self.assertIn("son.kin", self.names("admin"))
        self.assertIn("Kfet", self.names("pg"))
