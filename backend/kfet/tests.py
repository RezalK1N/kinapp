import time
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.base import Identity

from . import db
from .models import KfetLink, StatsSnapshot

NOW = int(time.time())


def make_kfet_schema():
    with connection.cursor() as cur:
        cur.execute("CREATE TABLE users (id integer, bucque varchar(50), fams varchar(10), proms varchar(10),"
                    " credit decimal(10,2), nom varchar(50), prenom varchar(50), email varchar(100), deleted integer)")
        cur.execute("CREATE TABLE consos (id integer, users_id integer, consomateur_id integer, produits_id integer,"
                    " date integer, montant decimal(10,2), quantite integer)")
        cur.execute("CREATE TABLE consos_lydia (id integer, users_id integer, montant decimal(10,2), date integer)")
        cur.execute("CREATE TABLE produits (id integer, name varchar(50), categorie_id integer)")
        cur.execute("CREATE TABLE categories (id integer, name varchar(50), entity_id integer)")
        cur.execute("CREATE TABLE entities (id integer, name varchar(50))")
        cur.execute("INSERT INTO entities VALUES (1, 'Kfet'), (2, 'Cvis')")
        cur.execute("INSERT INTO categories VALUES (1, 'Bières', 1), (2, 'Épicerie', 2)")
        cur.execute("INSERT INTO produits VALUES (1, 'Pinte', 1), (2, 'Chips', 2)")
        cur.execute(
            "INSERT INTO users VALUES (10, 'Zgeg 42', '46', '224', 12.50, 'Dupont', 'Jean', 'j@x.fr', 0),"
            " (11, 'Kom''', '87', '224', -3.00, 'Martin', 'Camille', 'c@x.fr', 0),"
            " (12, 'Homonyme', '1', '225', 0, 'Petit', 'Sam', '', 0), (13, 'Homonyme2', '2', '225', 0, 'Petit', 'Sam', '', 0),"
            " (14, 'Vieux', '3', '210', 5, 'Ancien', 'Paul', 'old@x.fr', 1)"
        )
        rows = [(1, 10, 10, 1, NOW - 3600, -2.5, 1), (2, 10, 10, 2, NOW - 7200, -1.2, 1), (3, 11, 11, 1, NOW - 60, -2.5, 2),
                (4, 10, 10, 1, NOW - 40 * 86400, -2.5, 1), (5, 10, 10, None, NOW - 100, 20, 1)]
        for r in rows:
            cur.execute("INSERT INTO consos VALUES (%s, %s, %s, %s, %s, %s, %s)", r)
        cur.execute("INSERT INTO consos_lydia VALUES (1, 10, 15, %s)", [NOW - 30])


class KfetTests(TestCase):
    def setUp(self):
        make_kfet_schema()
        cache.clear()
        p = mock.patch.object(db, "TEST_ALIAS", "default")
        p.start()
        self.addCleanup(p.stop)

    def client_for(self, **kw):
        ident = Identity(**{"username": "jdupont", "first_name": "Jean", "last_name": "Dupont", "email": "j@x.fr",
                            "proms": "224", **kw})
        c = APIClient()
        c.force_authenticate(sync_user(ident))
        return c

    def test_me_linked_by_email(self):
        r = self.client_for().get("/api/kfet/me").json()
        self.assertTrue(r["linked"])
        self.assertEqual((r["bucque"], r["balance"]), ("Zgeg 42", "12.50"))
        self.assertEqual(r["stats"]["count_year"], 3)  # consos des 365 derniers jours, sans l'opération
        self.assertEqual(r["stats"]["top_products"][0]["name"], "Pinte")
        self.assertEqual(KfetLink.objects.get().method, "email")

    def test_linked_by_name_when_email_differs(self):
        r = self.client_for(email="autre@x.fr").get("/api/kfet/me").json()
        self.assertEqual(r["bucque"], "Zgeg 42")
        self.assertEqual(KfetLink.objects.get().method, "name")

    def test_ambiguous_or_deleted_not_linked(self):
        c = self.client_for(username="spetit", first_name="Sam", last_name="Petit", email="", proms="225")
        self.assertFalse(c.get("/api/kfet/me").json()["linked"])
        c = self.client_for(username="old", first_name="Paul", last_name="Ancien", email="old@x.fr", proms="210")
        self.assertFalse(c.get("/api/kfet/me").json()["linked"])

    def test_manual_link_wins(self):
        c = self.client_for()
        from django.contrib.auth import get_user_model

        KfetLink.objects.create(user=get_user_model().objects.get(username="jdupont"), kfet_user_id=11, method="manual")
        self.assertEqual(c.get("/api/kfet/me").json()["bucque"], "Kom'")

    def test_history_merges_lydia_and_paginates(self):
        c = self.client_for()
        items = c.get("/api/kfet/me/history").json()
        self.assertEqual([i["kind"] for i in items[:3]], ["lydia", "operation", "conso"])
        self.assertEqual(items[0]["amount"], "15.00")
        older = c.get(f"/api/kfet/me/history?before={items[2]['date']}").json()
        self.assertTrue(all(i["date"] < items[2]["date"] for i in older))

    def test_general_stats_cached(self):
        c = self.client_for()
        s = c.get("/api/kfet/stats").json()
        self.assertEqual(s["count"], 3)  # 30 derniers jours, opérations exclues
        self.assertEqual(s["top_products"][0], {"name": "Pinte", "entity": "Kfet", "quantity": 3})
        self.assertEqual(len(s["per_day"]), 30)
        with connection.cursor() as cur:
            cur.execute("DELETE FROM consos")
        self.assertEqual(c.get("/api/kfet/stats").json()["count"], 3)  # servi depuis le snapshot
        self.assertEqual(StatsSnapshot.objects.count(), 1)

    def test_search(self):
        c = self.client_for()
        r = c.get("/api/kfet/search?q=zgeg").json()
        self.assertEqual([(x["bucque"], x["balance"]) for x in r], [("Zgeg 42", "12.50")])
        self.assertEqual(len(c.get("/api/kfet/search?q=224").json()), 2)
        self.assertEqual(c.get("/api/kfet/search?q=vieux").json(), [])  # supprimé
        with override_settings(KFET=dict(__import__("django.conf").conf.settings.KFET, SEARCH_SHOW_BALANCE=False)):
            self.assertIsNone(c.get("/api/kfet/search?q=zgeg").json()[0]["balance"])


class TextTests(TestCase):
    def test_fix_text(self):
        self.assertEqual(db.fix_text("JÃ©rÃ´me"), "Jérôme")
        self.assertEqual(db.fix_text("Jérôme"), "Jérôme")
        self.assertEqual(db.as_stored("jér"), ["jér", "jÃ©r"])


class KfetDisabledTests(TestCase):
    def test_503_when_not_configured(self):
        c = APIClient()
        c.force_authenticate(sync_user(Identity("x")))
        r = c.get("/api/kfet/me")
        self.assertEqual(r.status_code, 503)
