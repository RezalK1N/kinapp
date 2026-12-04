from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.providers.base import Identity


class MockLoginTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

    def _csrf(self):
        self.client.get("/api/auth/csrf")
        return self.client.cookies["csrftoken"].value

    def test_login_ok_and_me(self):
        token = self._csrf()
        r = self.client.post("/api/auth/login", {"username": "comm", "password": "kinapp"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["can_publish"])
        me = self.client.get("/api/me").json()
        self.assertEqual(me["bucque"], "Kom'")
        self.assertIn("resident", me["roles"])

    def test_login_bad_password(self):
        token = self._csrf()
        r = self.client.post("/api/auth/login", {"username": "pg", "password": "x"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 400)

    def test_login_requires_csrf(self):
        r = self.client.post("/api/auth/login", {"username": "pg", "password": "kinapp"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_me_requires_login(self):
        self.assertEqual(self.client.get("/api/me").status_code, 403)


@override_settings(KINAPP_AUTH_MODE="niki")
class NikiProviderTests(TestCase):
    def test_roles_refreshed_at_each_login(self):
        from accounts.backends import KinappBackend

        identity = Identity("jdupont", "Jean", "Dupont", bucque="Zgeg 42", roles=["comm"])
        with mock.patch("accounts.providers.niki.NikiProvider.authenticate", return_value=identity):
            user = KinappBackend().authenticate(None, username="jdupont", password="secret")
        self.assertEqual(user.profile.roles, ["comm"])
        self.assertFalse(user.has_usable_password())

        identity.roles = []
        with mock.patch("accounts.providers.niki.NikiProvider.authenticate", return_value=identity):
            user = KinappBackend().authenticate(None, username="jdupont", password="secret")
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.roles, [])

    @override_settings(NIKI={"METHOD": "http", "LOGIN_URL": "https://niki.test/api/check", "API_TOKEN": "t", "TIMEOUT": 1})
    def test_http_method(self):
        from accounts.providers.niki import NikiProvider

        directory = mock.Mock()
        directory.lookup.return_value = {"roles": ["admin"], "bucque": "Rézal", "fams": "23", "proms": "223"}
        ok = mock.Mock(status_code=200, json=lambda: {"first_name": "Alex"})
        with mock.patch("accounts.providers.niki.requests.post", return_value=ok) as post:
            ident = NikiProvider(directory).authenticate("alex", "pw")
        self.assertEqual(ident.roles, ["admin"])
        self.assertEqual(ident.first_name, "Alex")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer t")

        with mock.patch("accounts.providers.niki.requests.post", return_value=mock.Mock(status_code=401)):
            self.assertIsNone(NikiProvider(directory).authenticate("alex", "bad"))


class NikiDbMethodTests(TestCase):
    """Simule la BDD niki avec une table auth_user-like dans la base de test."""

    databases = {"default"}

    def setUp(self):
        from django.contrib.auth.hashers import make_password
        from django.db import connection

        with connection.cursor() as cur:
            cur.execute(
                "CREATE TABLE niki_user (username varchar(150), password varchar(128), first_name varchar(150),"
                " last_name varchar(150), email varchar(254), is_active bool)"
            )
            cur.execute(
                "INSERT INTO niki_user VALUES (%s, %s, 'Jean', 'Dupont', 'j@x.fr', %s), (%s, %s, '', '', '', %s)",
                ["jdupont", make_password("secret"), True, "parti", make_password("secret"), False],
            )

    def provider(self):
        from accounts.providers.niki import NikiProvider

        directory = mock.Mock()
        directory.lookup.return_value = {"roles": [], "bucque": "Zgeg 42", "fams": "", "proms": ""}
        return NikiProvider(directory, db_alias="default")

    def test_db_method(self):
        conf = {
            "METHOD": "db", "DB_TABLE": "niki_user", "DB_COL_USERNAME": "username", "DB_COL_PASSWORD": "password",
            "DB_COL_FIRST_NAME": "first_name", "DB_COL_LAST_NAME": "last_name", "DB_COL_EMAIL": "email",
            "DB_COL_ACTIVE": "is_active",
        }
        with override_settings(NIKI=conf):
            p = self.provider()
            ident = p.authenticate("jdupont", "secret")
            self.assertEqual((ident.first_name, ident.bucque), ("Jean", "Zgeg 42"))
            self.assertIsNone(p.authenticate("jdupont", "faux"))
            self.assertIsNone(p.authenticate("inconnu", "secret"))
            self.assertIsNone(p.authenticate("parti", "secret"))  # compte désactivé
