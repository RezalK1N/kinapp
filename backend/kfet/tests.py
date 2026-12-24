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
                    " credit decimal(10,2), nom varchar(50), prenom varchar(50), email varchar(100), deleted integer, blairal varchar(30))")
        cur.execute("CREATE TABLE consos (id integer, users_id integer, consomateur_id integer, produits_id integer,"
                    " date integer, montant decimal(10,2), quantite integer)")
        cur.execute("CREATE TABLE consos_lydia (id integer, users_id integer, montant decimal(10,2), date integer)")
        cur.execute("CREATE TABLE produits (id integer, name varchar(50), categorie_id integer)")
        cur.execute("CREATE TABLE categories (id integer, name varchar(50), entity_id integer)")
        cur.execute("CREATE TABLE entities (id integer, name varchar(50))")
        cur.execute("INSERT INTO entities VALUES (1, 'Kfet'), (2, 'Cvis')")
        cur.execute("INSERT INTO categories VALUES (1, 'Bières', 1), (2, 'Épicerie', 2)")
        cur.execute("INSERT INTO produits VALUES (1, 'Pinte', 1), (2, 'Chips', 2), (3, 'HelloAsso', 1)")
        cur.execute(
            "INSERT INTO users VALUES (10, 'Zgeg 42', '46', '224', 12.50, 'Dupont', 'Jean', 'j@x.fr', 0, '06 11 22 33 44'),"
            " (11, 'Kom''', '87', '224', -3.00, 'Martin', 'Camille', 'c@x.fr', 0, '+33 7 00 00 00 46'),"
            " (12, 'Homonyme', '1', '225', 0, 'Petit', 'Sam', '', 0, '0699999999'),"
            " (13, 'Homonyme2', '2', '225', 0, 'PETIT', 'Sàm', '', 0, '06 99 99 99 99'),"
            " (14, 'Vieux', '3', '210', 5, 'Ancien', 'Paul', 'old@x.fr', 1, '')"
        )
        # montant > 0 = conso, < 0 = rechargement (HelloAsso) ; une ligne datée dans le futur.
        rows = [(1, 10, 10, 1, NOW - 3600, 2.5, 1), (2, 10, 11, 2, NOW - 7200, 1.2, 1), (3, 11, 11, 1, NOW - 60, 2.5, 2),
                (4, 10, 10, 1, NOW - 40 * 86400, 2.5, 1), (5, 10, 10, 3, NOW - 100, -20.57, 1),
                (6, 10, 10, 1, NOW + 7 * 365 * 86400, 2.5, 1)]
        for r in rows:
            cur.execute("INSERT INTO consos VALUES (%s, %s, %s, %s, %s, %s, %s)", r)
        # Demande de recharge « en attente » (créée avant paiement) : jamais affichée.
        cur.execute("INSERT INTO consos_lydia VALUES (1, 10, -15, %s)", [NOW - 30])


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

    def test_norm_phone(self):
        from .linking import norm_phone

        for raw in ["06 11 22 33 44", "+33 6 11 22 33 44", "0033611223344", "33611223344", "611223344", "06.11.22.33.44"]:
            self.assertEqual(norm_phone(raw), "0611223344", raw)
        for bad in ["", "123", "5611223344", "+44 20 7946 0958"]:
            self.assertEqual(norm_phone(bad), "", bad)

    def test_phone_first_but_not_if_duplicated(self):
        c = self.client_for(username="kom", first_name="X", last_name="Y", email="", phone="0700000046")
        self.assertEqual(c.get("/api/kfet/me").json()["bucque"], "Kom'")
        self.assertEqual(KfetLink.objects.get().method, "phone")
        # Numéro en double côté Kfet : ignoré.
        c = self.client_for(username="dbl", first_name="X", last_name="Z", email="", phone="0699999999")
        self.assertFalse(c.get("/api/kfet/me").json()["linked"])

    def test_me_linked_by_normalized_name_first(self):
        r = self.client_for(first_name="JEAN", last_name="dupont", email="autre@x.fr").get("/api/kfet/me").json()
        self.assertTrue(r["linked"])
        self.assertEqual((r["bucque"], r["balance"]), ("Zgeg 42", "12.50"))
        self.assertEqual(r["stats"]["count_year"], 3)  # consos de l'année, sans recharge ni date future
        self.assertEqual(r["stats"]["total_year"], "6.20")
        self.assertEqual(KfetLink.objects.get().method, "name")

    def test_linked_by_email_when_name_differs(self):
        r = self.client_for(first_name="J.", last_name="D.").get("/api/kfet/me").json()
        self.assertEqual(r["bucque"], "Zgeg 42")
        self.assertEqual(KfetLink.objects.get().method, "email")

    def test_kfet_values_fill_profile(self):
        c = self.client_for(username="z", proms="")
        c.get("/api/kfet/me")
        me = c.get("/api/me").json()
        self.assertEqual((me["bucque"], me["fams"], me["proms"]), ("Zgeg 42", "46", "224"))
        c.patch("/api/me", {"custom_bucque": "Zgeg"}, format="json")
        self.assertEqual(c.get("/api/me").json()["bucque"], "Zgeg")  # saisie > Kfet

    def test_homonyms_and_deleted_not_linked(self):
        c = self.client_for(username="spetit", first_name="Sam", last_name="Petit", email="", proms="225")
        self.assertFalse(c.get("/api/kfet/me").json()["linked"])
        c = self.client_for(username="old", first_name="Paul", last_name="Ancien", email="old@x.fr", proms="210")
        self.assertFalse(c.get("/api/kfet/me").json()["linked"])

    def test_claim_then_validation_by_zikfet(self):
        pg = self.client_for(username="spetit", first_name="Sam", last_name="Petit", email="")
        r = pg.post("/api/kfet/me/claim", {"kfet_user_id": 13}, format="json").json()
        self.assertEqual(r["pending"]["bucque"], "Homonyme2")
        self.assertFalse(pg.get("/api/kfet/me").json()["linked"])  # pas avant validation
        self.assertEqual(pg.get("/api/kfet/claims").status_code, 403)
        zk = APIClient()
        zk.force_authenticate(sync_user(Identity("zk", roles=["zikfet"])))
        claims = zk.get("/api/kfet/claims").json()
        self.assertEqual(claims[0]["fiche"]["id"], 13)
        self.assertEqual(zk.post(f"/api/kfet/claims/{claims[0]['id']}/approve").status_code, 200)
        self.assertEqual(pg.get("/api/kfet/me").json()["bucque"], "Homonyme2")
        # Une fiche peut avoir plusieurs comptes niki : le valideur le voit.
        other = self.client_for(username="autre", first_name="X", last_name="Y", email="")
        self.assertEqual(other.post("/api/kfet/me/claim", {"kfet_user_id": 13}, format="json").status_code, 200)
        self.assertEqual(zk.get("/api/kfet/claims").json()[0]["already_linked_to"], ["spetit"])

    def test_manual_link_wins(self):
        c = self.client_for()
        from django.contrib.auth import get_user_model

        KfetLink.objects.create(user=get_user_model().objects.get(username="jdupont"), kfet_user_id=11, method="manual")
        self.assertEqual(c.get("/api/kfet/me").json()["bucque"], "Kom'")

    def test_history_signs_payer_and_future(self):
        c = self.client_for()
        items = c.get("/api/kfet/me/history").json()
        self.assertEqual([(i["kind"], i["amount"]) for i in items[:2]],
                         [("recharge", "20.57"), ("conso", "-2.50")])
        self.assertFalse(any(i["id"].startswith("l") or "Lydia" in i["label"] for i in items))
        self.assertTrue(all(i["date"] <= NOW + 5 for i in items))  # pas la ligne de 2033
        chips = next(i for i in items if i["label"] == "Chips")
        self.assertEqual((chips["amount"], chips["for"]), ("-1.20", "Kom'"))
        older = c.get(f"/api/kfet/me/history?before={items[1]['date']}").json()
        self.assertTrue(older and all(i["date"] < items[1]["date"] for i in older))

    def test_pies_and_other_pg_page(self):
        c = self.client_for()
        self.assertIsNone(c.get("/api/kfet/me?light=1").json()["stats"])  # accueil : solde seul
        s = c.get("/api/kfet/me").json()["stats"]
        self.assertEqual({p["label"] for p in s["pie_entities"]}, {"Kfet", "Cvis"})
        self.assertEqual(s["pie_products"][0], {"label": "Pinte", "amount": "5.00"})
        self.assertEqual({p["label"] for p in s["pie_categories"]}, {"Bières", "Épicerie"})
        r = c.get("/api/kfet/pg/11").json()
        self.assertEqual((r["bucque"], r["is_me"]), ("Kom'", False))
        self.assertTrue(c.get("/api/kfet/pg/10").json()["is_me"])
        self.assertEqual(c.get("/api/kfet/pg/14").status_code, 404)  # supprimé
        self.assertEqual(len(c.get("/api/kfet/pg/11/history").json()), 1)
        with override_settings(KFET=dict(__import__("django.conf").conf.settings.KFET, OTHERS_PAGE_ROLES=["zikfet"])):
            self.assertEqual(c.get("/api/kfet/pg/11").status_code, 403)

    def test_general_stats_cached(self):
        c = self.client_for()
        s = c.get("/api/kfet/stats").json()
        self.assertEqual((s["count"], s["total"]), (3, "6.20"))  # 30 jours, consos seulement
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

    def test_directory_uses_kfet_values(self):
        from accounts import directory

        with override_settings(KINAPP_AUTH_MODE="mock"), mock.patch.object(
            directory, "_mock_entries",
            return_value=[dict(username="jd", bucque="", fams="", proms=".24", first_name="Jean", last_name="Dupont",
                               chambre="", phone="", email="")],
        ):
            e = directory.entries()[0]
        self.assertEqual((e["name"], e["fams"], e["proms"]), ("Zgeg 42", "46", "224"))
        self.assertNotIn("email", e)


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


class CvisTests(TestCase):
    def setUp(self):
        make_kfet_schema()
        with connection.cursor() as cur:
            cur.execute("INSERT INTO categories VALUES (3, 'Hygiène', 2)")
            cur.execute("INSERT INTO produits VALUES (4, ' Savon ', 3), (5, 'Vieux truc', 2)")
            # Savon vendu il y a 10 jours, vieux truc il y a deux ans.
            cur.execute("INSERT INTO consos VALUES (20, 10, 10, 4, %s, 1.5, 3)", [NOW - 10 * 86400])
            cur.execute("INSERT INTO consos VALUES (21, 10, 10, 5, %s, 1.0, 1)", [NOW - 700 * 86400])
        cache.clear()
        p = mock.patch.object(db, "TEST_ALIAS", "default")
        p.start()
        self.addCleanup(p.stop)
        self.c = APIClient()
        self.c.force_authenticate(sync_user(Identity(username="jdupont", first_name="Jean", last_name="Dupont",
                                                     email="j@x.fr", proms="224")))

    def test_lists_only_cvis_products_without_optional_columns(self):
        self.assertEqual([p["name"] for p in self.c.get("/api/cvis/products").json()["products"]], ["Savon", "Chips"])
        r = self.c.get("/api/cvis/products?all=1").json()
        self.assertEqual([p["name"] for p in r["products"]], ["Savon", "Chips", "Vieux truc"])
        self.assertFalse(r["has_price"])
        self.assertFalse(r["has_stock"])
        self.assertEqual(r["active_rule"], "sales")
        by = {p["name"]: p for p in r["products"]}
        self.assertTrue(by["Chips"]["active"])
        self.assertFalse(by["Vieux truc"]["active"])
        self.assertEqual(by["Savon"]["sold_30d"], 3)
        self.assertIsNone(by["Savon"]["price"])

    def test_uses_price_and_deleted_when_readable(self):
        with connection.cursor() as cur:
            cur.execute("ALTER TABLE produits ADD COLUMN prix decimal(10,2)")
            cur.execute("ALTER TABLE produits ADD COLUMN deleted integer DEFAULT 0")
            cur.execute("ALTER TABLE produits ADD COLUMN dispos integer DEFAULT -1")
            cur.execute("UPDATE produits SET dispos = 0 WHERE id = 5")
            cur.execute("UPDATE produits SET dispos = 12 WHERE id = 2")
            cur.execute("UPDATE produits SET prix = 1.2 WHERE id = 2")
            cur.execute("UPDATE produits SET deleted = 1 WHERE id = 4")
        r = self.c.get("/api/cvis/products?all=1").json()
        self.assertTrue(r["has_price"])
        self.assertEqual(r["active_rule"], "deleted")
        by = {p["name"]: p for p in r["products"]}
        self.assertEqual(by["Chips"]["price"], "1.20")
        self.assertFalse(by["Savon"]["active"])
        self.assertTrue(by["Vieux truc"]["active"])
        self.assertTrue(r["has_stock"])
        self.assertEqual(by["Chips"]["stock"], 12)
        self.assertEqual(by["Vieux truc"]["stock"], 0)
        self.assertIsNone(by["Savon"]["stock"])  # -1 = stock non suivi

    def test_requires_login(self):
        self.assertIn(APIClient().get("/api/cvis/products").status_code, (401, 403))
