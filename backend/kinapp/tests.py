from unittest import mock

from django.test import SimpleTestCase, TestCase


class HealthTests(TestCase):
    def test_ok_without_login(self):
        r = self.client.get("/api/health")
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True}))

    def test_db_down(self):
        with mock.patch("kinapp.health.connection.ensure_connection", side_effect=Exception("down")):
            self.assertEqual(self.client.get("/api/health").status_code, 503)


class ProdSettingsTests(SimpleTestCase):
    def test_csrf_origins_from_hosts(self):
        """Sans DJANGO_CSRF_TRUSTED_ORIGINS, la prod fait confiance à https://<hôte>."""
        from kinapp.settings import default_csrf_origins

        self.assertEqual(default_csrf_origins(False, ["kinapp.example.org", ".example.org", "*"]),
                         ["https://kinapp.example.org"])
        self.assertEqual(default_csrf_origins(True, ["x"]), ["http://localhost:4677"])
