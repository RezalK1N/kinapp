import csv
import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.base import Identity
from kfet import db

from . import exports, importer, ledger, market
from .management.commands.caisse_verif import problems
from .models import (Account, ApiKey, AuditLog, Category, Delivery, Entity, LedgerError, Line, Market, Product, Right, Ticket)

U = "/api/caisse/"


def make_old_kfet(cur, extra=True):
    more = ", infos text, color text" if extra else ""
    cur.execute("CREATE TABLE entities (id integer, name text)")
    cur.execute(f"CREATE TABLE categories (id integer, name text, entity_id integer{more})")
    cur.execute("CREATE TABLE produits (id integer, name text, categorie_id integer, prix real, dispos integer, deleted integer"
                + (", ref text, prix_fixe integer, admin_level integer)" if extra else ")"))
    cur.execute("CREATE TABLE users (id integer, bucque text, fams text, proms text, nom text, prenom text, email text,"
                " credit real, deleted integer"
                + (", debucquable integer, description text, blairal text, chrono real, date_negats integer)" if extra else ")"))
    cur.execute("INSERT INTO entities VALUES (1, 'Kfet'), (2, 'Cvis'), (3, 'Wallstreet')")
    if extra:
        cur.execute("INSERT INTO categories VALUES (1, 'Bières', 1, '', '#aa0000'), (2, 'Biffute', 1, 'se_prepare_en_biffute', 'x'),"
                    " (3, 'Remises', 1, 'remise_argent', ''), (4, 'Snack', 2, '', '')")
        cur.execute("INSERT INTO produits VALUES (1, 'Pinte', 1, 2.5, 3, 0, 'b1', 1, 0), (2, 'Croque', 2, 2, -1, 0, '12', 1, 0),"
                    " (3, 'Liquide', 3, 0, -1, 0, 'L', 0, 1), (4, 'Divers', 4, 1, -1, 0, 'D', 0, 2),"
                    " (5, 'Vieux', 1, 1, 0, 1, '', 1, 0), (8309, 'helloasso', 1, 0, -1, 0, '', 0, 0)")
        cur.execute("INSERT INTO users VALUES (1, 'Clio', '46', '225', 'Dupont', 'Léa', 'a@example.org', 12.3, 0, 1, '', '', -1, 0),"
                    " (2, 'Zorro', '7', '224', '', '', '', -4.5, 0, 0, 'caution', '0600000000', 12.5, 1700000000),"
                    " (3, 'Parti', '', '', '', '', '', 3, 1, 1, '', '', -1, 0)")


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.team = self.user("team", ["admin", "rezal"])
        self.vp = self.user("vp", [])
        self.kfet = Entity.objects.create(name="Kfet", register_ips="192.0.2.0/28")
        self.cvis = Entity.objects.create(name="C'vis")
        self.cat = Category.objects.create(entity=self.kfet, name="Bar")
        self.beer = Product.objects.create(category=self.cat, name="Pinte", code="B1", price=D("2.50"), stock=3, cost=D("1"))
        self.free = Product.objects.create(category=self.cat, name="Divers")
        self.a = Account.objects.create(bucque="Clio", proms="225")
        self.b = Account.objects.create(bucque="Zorro", proms="224")
        self.c = self.client_for(self.team)

    def user(self, name, roles):
        u = sync_user(Identity(username=name, first_name=name, last_name="", email="", roles=roles))
        u.profile.terms_version = settings.KINAPP_LEGAL["TERMS_VERSION"]
        u.profile.save()
        return u

    def client_for(self, user, ip="198.51.100.9"):
        c = APIClient(REMOTE_ADDR=ip)
        c.force_authenticate(user)
        return c

    def post(self, path, client=None, **data):
        data.setdefault("key", str(uuid.uuid4()))
        data.setdefault("entity", self.kfet.pk)
        return (client or self.c).post(U + path, data, format="json")

    def sell(self, account=None, items=None, client=None, **kw):
        return self.post("debucquer", client, account=(account or self.a).pk,
                         items=items or [{"product": self.beer.pk, "quantity": 1}], **kw)

    def top(self, amount, account=None):
        r = self.post("recharger", account=(account or self.a).pk, amount=str(amount), method="cash")
        self.assertEqual(r.status_code, 201, r.data)

    def balance(self, account):
        account.refresh_from_db()
        return account.balance

    def tearDown(self):
        self.assertEqual(problems(), [])


class AccessTests(Base):
    def test_only_team_rezal_enters(self):
        Right.objects.create(user=self.vp, perms=["debit"])
        for path in ("session", "pg", f"produits?entity={self.kfet.pk}", f"bourse?entity={self.kfet.pk}", "histoire", "stats"):
            self.assertEqual(self.client_for(self.vp).get(U + path).status_code, 403, path)
            self.assertIn(APIClient().get(U + path).status_code, (401, 403), path)
        self.assertEqual(self.sell(client=self.client_for(self.vp)).status_code, 403)
        self.assertEqual(self.c.get(U + "session").status_code, 200)
        self.assertTrue(self.c.get("/api/me").data["can_caisse"])
        self.assertFalse(self.client_for(self.vp).get("/api/me").data["can_caisse"])

    def test_light_till_session(self):
        """Ce dont /comptoir/ a besoin : qui est là, et pourquoi quelqu'un n'entre pas."""
        r = self.c.get(U + "session").data
        self.assertEqual((r["username"], r["allow_dip"]), ("team", False))
        self.assertEqual(self.client_for(self.vp).get(U + "session").data["code"], "not_allowed")
        self.team.profile.terms_version = ""
        self.team.profile.save()
        self.assertEqual(self.c.get(U + "session").data["code"], "terms")
        self.assertNotIn("code", APIClient().get(U + "session").data)  # pas connecté : la page montre la connexion

    def test_every_route_goes_through_the_door(self):
        from .urls import urlpatterns

        c = self.client_for(self.vp)
        for p in urlpatterns:
            route = str(p.pattern).replace("<int:pk>", "1").replace("<uuid:pk>", str(uuid.uuid4()))
            route = route.replace("<uuid:batch>", str(uuid.uuid4())).replace("<str:what>", "pg").replace("<int:account>", "1")
            self.assertNotIn("<", route)
            codes = {getattr(c, m)("/api/" + route, {}, format="json").status_code for m in ("get", "post", "patch", "delete")}
            self.assertLessEqual(codes, {403, 405}, route)

    @mock.patch.dict("django.conf.settings.CAISSE", {"ACCESS_GROUPS": []})
    def test_rights_by_place_and_register(self):
        self.assertEqual(self.client_for(self.vp).get(U + "session").status_code, 403)
        right = Right.objects.create(user=self.vp, entity=self.kfet, perms=["debit"])
        self.top(5)
        here, away = self.client_for(self.vp, "192.0.2.5"), self.client_for(self.vp)
        self.assertEqual(self.sell(client=away).status_code, 403)  # pas un PC de caisse
        r = self.sell(client=here)
        self.assertEqual(r.status_code, 201)
        self.assertEqual([e["name"] for e in here.get(U + "session").data["entities"]], ["Kfet"])
        self.assertEqual(self.sell(client=here, entity=self.cvis.pk).status_code, 400)
        self.assertEqual(self.post("recharger", here, account=self.a.pk, amount="5", method="cash").status_code, 403)
        self.assertEqual(here.get(U + "droits").status_code, 403)
        self.assertEqual(here.get(U + "stats").status_code, 403)
        # Il annule son propre débucquage, pas celui d'un autre.
        other = self.sell()
        self.assertEqual(self.post(f"operations/{other.data['ticket']['id']}/annuler", here).status_code, 403)
        self.assertEqual(self.post(f"operations/{r.data['ticket']['id']}/annuler", here).status_code, 201)
        right.remote = True
        right.save()
        self.assertEqual(self.sell(client=away).status_code, 201)

    def test_grips_see_everything_and_run_only_the_treasury(self):
        from content.audiences import _KEY

        cache.set(_KEY, {"grip'sso": {"vp"}}, 60)
        self.top(5)
        sold = self.sell().data["ticket"]["id"]
        # Depuis un PC de caisse, pour que seul le manque de droit bloque.
        c = self.client_for(self.vp, "192.0.2.5")
        self.assertTrue(c.get("/api/me").data["can_caisse"])
        session = c.get(U + "session").data
        self.assertEqual([e["perms"] for e in session["entities"]], [["stats", "treasury"]] * 2)
        self.assertFalse(session["is_admin"])
        k = self.kfet.pk
        for path in ("pg", f"pg/{self.a.pk}", f"produits?entity={k}", f"stats?entity={k}", "operations", "histoire",
                     f"bourse?entity={k}"):
            self.assertEqual(c.get(U + path).status_code, 200, path)

        from .urls import urlpatterns

        before = Ticket.objects.count()
        for p in urlpatterns:
            route = str(p.pattern).replace("<int:pk>", "1").replace("<uuid:pk>", str(uuid.uuid4()))
            route = route.replace("<uuid:batch>", str(uuid.uuid4())).replace("<str:what>", "pg").replace("<int:account>", "1")
            for m in ("post", "patch", "delete"):
                self.assertGreaterEqual(getattr(c, m)("/api/" + route, {"entity": k}, format="json").status_code, 400, (m, route))
        self.assertEqual(self.sell(client=c).status_code, 403)
        self.assertEqual(self.post("recharger", c, account=self.a.pk, amount="5", method="cash").status_code, 403)
        self.assertEqual(self.post(f"operations/{sold}/annuler", c).status_code, 403)
        self.assertEqual(c.get(U + "droits").status_code, 403)
        self.assertEqual(Ticket.objects.count(), before)
        # Retiré du groupe dans niki : la porte se referme sans reconnexion.
        cache.set(_KEY, {}, 60)
        self.assertEqual(c.get(U + "session").status_code, 403)

    def test_bad_register_address(self):
        url = f"{U}lieux/{self.kfet.pk}"
        for bad in ("chat", "0.0.0.0/0", "::/0"):
            self.assertEqual(self.c.patch(url, {"register_ips": bad}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(url, {"register_ips": "192.0.2.7"}, format="json").status_code, 200)


class LedgerTests(Base):
    def test_sale_stock_cancel(self):
        self.top(20)
        r = self.sell(items=[{"product": self.beer.pk, "quantity": 5}, {"product": self.free.pk, "price": "0,30"}])
        self.assertEqual(r.data["account"]["balance"], "7.20")
        self.beer.refresh_from_db()
        self.assertEqual(self.beer.stock, 0)  # il n'y en avait que 3
        t = r.data["ticket"]["id"]
        self.assertEqual(self.post(f"operations/{t}/annuler").status_code, 201)
        self.assertEqual(self.post(f"operations/{t}/annuler").status_code, 403)
        self.beer.refresh_from_db()
        self.assertEqual((self.balance(self.a), self.beer.stock), (D("20.00"), 3))

    def test_same_key_debits_once(self):
        self.top(10)
        key = str(uuid.uuid4())
        self.sell(key=key)
        self.sell(key=key)
        self.assertEqual(self.balance(self.a), D("7.50"))
        self.assertEqual(self.sell(account=self.b, key=key).status_code, 400)

    @mock.patch.dict("django.conf.settings.CAISSE", {"ACCESS_GROUPS": []})
    def test_negative_needs_the_right(self):
        right = Right.objects.create(user=self.vp, perms=["debit"], remote=True)
        c = self.client_for(self.vp)
        self.top(1)
        r = self.sell(client=c)
        self.assertEqual((r.status_code, r.data["code"]), (400, "negative"))
        with mock.patch.dict("django.conf.settings.CAISSE", {"ALLOW_DIP": True}):
            self.assertEqual(self.sell(client=c).status_code, 201)  # une fois
            self.assertEqual(self.sell(client=c).status_code, 400)
        right.perms = ["debit", "negative"]
        right.save()
        self.assertEqual(self.sell(client=c).status_code, 201)
        self.a.refresh_from_db()
        self.assertIsNotNone(self.a.negative_since)
        self.top(50)
        self.a.refresh_from_db()
        self.assertIsNone(self.a.negative_since)

    def test_bad_inputs(self):
        self.top(10)
        for items in ([], None, [1], [{"product": self.beer.pk, "quantity": 0}], [{"product": self.beer.pk, "quantity": -2}],
                      [{"product": self.beer.pk, "quantity": 1.5}], [{"product": "x"}], [{"product": self.free.pk}],
                      [{"product": self.free.pk, "price": "-3"}], [{"product": self.free.pk, "price": "NaN"}],
                      [{"product": self.free.pk, "price": "1.001"}], [{"product": self.beer.pk, "price": "1"}]):
            r = self.post("debucquer", account=self.a.pk, items=items)
            self.assertEqual(r.status_code, 400, items)
        self.a.debitable = False
        self.a.save()
        self.assertEqual(self.sell().data["code"], "blocked")
        self.assertEqual(self.post("recharger", account=self.a.pk, amount="-5", method="cash").status_code, 400)
        self.assertEqual(self.post("corriger", account=self.a.pk, amount="5", reason=" ").status_code, 400)
        self.assertEqual(self.balance(self.a), D("10.00"))

    def test_pay_for_someone_else(self):
        self.top(10)
        r = self.sell(consumer=self.b.pk)
        self.assertEqual(r.data["ticket"]["label"], "Pinte (pour Zorro)")
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (D("7.50"), D("0.00")))

    def test_gift(self):
        self.top(10)
        self.assertEqual(self.post("don", account=self.a.pk, to=self.b.pk, amount="4").status_code, 201)
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (D("6.00"), D("4.00")))
        self.assertEqual(self.post("don", account=self.a.pk, to=self.b.pk, amount="7").status_code, 400)
        self.assertEqual(self.post("don", account=self.a.pk, to=self.a.pk, amount="1").status_code, 400)

    def test_journal_is_append_only(self):
        self.top(10)
        t = Ticket.objects.get()
        with self.assertRaises(LedgerError):
            t.save()
        with self.assertRaises(LedgerError):
            Ticket.objects.all().delete()
        with self.assertRaises(LedgerError):
            Ticket.objects.update(amount=3)
        # Le compte Kinapp du débucqueur peut disparaître : le ticket reste, avec son nom.
        get_user_model().objects.get(pk=self.team.pk).delete()
        t = Ticket.objects.get()
        self.assertEqual((t.operator, t.operator_name), (None, "team"))

    def test_kitchen_queue(self):
        self.top(20)
        self.cat.kitchen = True
        self.cat.save()
        t = self.sell(items=[{"product": self.beer.pk, "quantity": 2}]).data["ticket"]["id"]
        url = U + f"livraisons?entity={self.kfet.pk}"
        row = self.c.get(url).data[0]
        self.assertEqual((row["remaining"], row["for"]), (2, "Clio"))
        self.assertEqual(self.post(f"livraisons/{row['id']}").data["remaining"], 1)
        self.post(f"operations/{t}/annuler")
        self.assertEqual(self.c.get(url).data, [])
        self.cat.kitchen = False
        self.cat.save()
        self.sell(deliver=True)
        self.assertEqual(len(self.c.get(url).data), 1)


class GroupTests(Base):
    def ids(self):
        return [self.a.pk, self.b.pk]

    def test_split(self):
        self.assertEqual(ledger.split(D("10.00"), 3), [D("3.34"), D("3.33"), D("3.33")])
        for total, n in ((D("0.07"), 7), (D("123.45"), 46), (D("99.99"), 77)):
            self.assertEqual(sum(ledger.split(total, n)), total)

    def test_group_credit_and_cancel(self):
        key = str(uuid.uuid4())
        for _ in range(2):  # renvoyé deux fois : crédité une fois
            r = self.post("groupe", key=key, accounts=self.ids(), amount="10", reason="Reste soirée")
            self.assertEqual((r.status_code, r.data["count"], r.data["total"]), (201, 2, "20.00"))
        self.assertEqual(self.balance(self.a), D("10.00"))
        self.assertEqual(self.post(f"lots/{key}/annuler").data["count"], 2)
        self.assertEqual(self.post(f"lots/{key}/annuler").status_code, 400)
        self.assertEqual(self.balance(self.a), D("0.00"))
        self.assertTrue(self.c.get(U + "lots").data[0]["cancelled"])

    def test_group_sale_all_or_nothing(self):
        self.post("groupe", accounts=self.ids(), amount="10", reason="x")
        r = self.post("groupe/debucquer", accounts=self.ids(), product=self.beer.pk)
        self.assertEqual((r.status_code, r.data["total"]), (201, "-5.00"))
        self.beer.refresh_from_db()
        self.assertEqual(self.beer.stock, 1)
        self.post(f"lots/{r.data['batch']}/annuler")
        self.beer.refresh_from_db()
        self.assertEqual(self.beer.stock, 3)
        self.b.debitable = False
        self.b.save()
        self.assertEqual(self.post("groupe/debucquer", accounts=self.ids(), product=self.beer.pk).status_code, 400)
        self.assertEqual(self.balance(self.a), D("10.00"))
        self.assertEqual(self.post("groupe", accounts=[self.a.pk, self.a.pk], amount="1", reason="x").status_code, 400)


class Open(Base):
    """Comme après l'ouverture : entre qui a un droit de caisse."""

    def setUp(self):
        super().setUp()
        opened = mock.patch.dict("django.conf.settings.CAISSE", {"ACCESS_GROUPS": []})
        opened.start()
        self.addCleanup(opened.stop)


class MealTests(Open):
    """Le trésorier ouvre et clôture ; les débucqueurs inscrivent pendant le repas."""

    def setUp(self):
        super().setUp()
        self.tres, self.other = self.user("tres", []), self.user("autre", [])
        Right.objects.create(user=self.tres, perms=["treasury"])
        for u in (self.vp, self.other):
            Right.objects.create(user=u, entity=self.kfet, perms=["debit"])
        # Aucun n'est sur un PC de caisse : un repas se gère à table.
        self.t, self.o, self.o2 = (self.client_for(u) for u in (self.tres, self.vp, self.other))
        self.top(20)
        self.top(3, self.b)
        self.url = f"repas/{self.open(self.t).data['id']}"

    def open(self, client, **kw):
        return self.post("repas", client, **{"title": "Raclette", "total": "7,01", "min_balance": "5", **kw})

    def edit(self, client, **data):
        return client.patch(U + self.url, data, format="json")

    def add(self, client, *accounts):
        return self.post(self.url + "/inscrits", client, accounts=[a.pk for a in accounts])

    def remove(self, client, account):
        return client.delete(f"{U}{self.url}/inscrits/{account.pk}")

    def close(self, client, *accounts, total="7.01"):
        return self.post(self.url + "/cloturer", client, guests=[a.pk for a in accounts], total=total)

    def test_only_a_treasurer_opens_edits_and_closes(self):
        self.assertEqual(self.open(self.o).status_code, 403)
        self.add(self.o, self.a)
        self.assertEqual(self.edit(self.o, total="1").status_code, 403)
        self.assertEqual(self.o.delete(U + self.url).status_code, 403)
        self.assertEqual(self.close(self.o, self.a).status_code, 403)
        self.assertEqual(self.edit(self.t, total="1500").data["total"], "1500.00")
        for bad in ({"title": " "}, {"total": "0"}, {"total": "-3"}, {"min_balance": "-1"}):
            self.assertEqual(self.edit(self.t, **bad).status_code, 400, bad)
        self.assertEqual(self.balance(self.a), D("20.00"))  # rien n'est débité avant la clôture

    def test_balance_rule_and_treasurer_override(self):
        self.assertEqual(self.add(self.o, self.a).status_code, 201)
        r = self.add(self.o, self.b)
        self.assertEqual((r.status_code, r.data["code"]), (400, "negative"))
        self.assertIn("Zorro", r.data["detail"])
        self.assertEqual(self.add(self.t, self.b).data["count"], 2)
        self.assertEqual(self.add(self.o, self.a).data["count"], 2)  # déjà inscrit : rien ne change
        # Un débucqueur retire seulement ceux qu'il a inscrits, le trésorier n'importe qui.
        self.assertEqual(self.remove(self.o2, self.a).status_code, 403)
        self.assertEqual(self.remove(self.o, self.b).status_code, 403)
        self.assertEqual(self.remove(self.o, self.a).data["count"], 1)
        self.assertEqual(self.remove(self.t, self.b).data["count"], 0)
        self.assertEqual(self.close(self.t).status_code, 400)  # personne

    def test_close_debits_everyone_once(self):
        self.add(self.o, self.a)
        self.assertEqual(self.close(self.t, self.a, self.b).data["code"], "changed")
        self.add(self.t, self.b)
        self.assertEqual(self.close(self.t, self.a, self.b, total="8").data["code"], "changed")
        shares = [g["share"] for g in self.t.get(U + self.url).data["guests"]]
        self.assertEqual(shares, ["3.51", "3.50"])
        for _ in range(2):  # renvoyée : débitée une fois
            r = self.close(self.t, self.a, self.b)
            self.assertEqual((r.status_code, r.data["status"]), (200, "closed"), r.data)
        self.assertEqual([g["share"] for g in r.data["guests"]], shares)
        # Zorro passe en négat's : le trésorier l'a inscrit en le sachant.
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (D("16.49"), D("-0.50")))
        for again in (self.add(self.t, self.a), self.t.delete(U + self.url), self.edit(self.t, total="1")):
            self.assertEqual(again.data["code"], "closed")
        batch = self.url.split("/")[1]
        self.assertEqual(self.post(f"lots/{batch}/annuler", self.o).status_code, 403)
        self.assertEqual(self.post(f"lots/{batch}/annuler", self.t).data["count"], 2)
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (D("20.00"), D("3.00")))
        self.assertTrue(self.t.get(f"{U}repas?entity={self.kfet.pk}").data[0]["cancelled"])

    def test_blocked_and_dropped(self):
        self.add(self.t, self.a, self.b)
        Account.objects.filter(pk=self.b.pk).update(debitable=False)
        self.assertEqual(self.close(self.t, self.a, self.b).data["code"], "blocked")
        self.assertEqual(self.t.delete(U + self.url).data["status"], "dropped")
        self.assertEqual(self.close(self.t, self.a, self.b).data["code"], "closed")
        self.assertEqual(self.balance(self.a), D("20.00"))
        # Un trésorier d'un autre lieu ne voit pas ce repas.
        Right.objects.filter(user=self.other).update(entity=self.cvis, perms=["treasury"])
        self.assertEqual(self.o2.get(U + self.url).status_code, 404)
        self.assertEqual(self.add(self.o2, self.a).data["code"], "missing")


class LevelTests(Open):
    def setUp(self):
        super().setUp()
        self.right = Right.objects.create(user=self.vp, perms=["debit", "products"], level=1, remote=True)
        self.v = self.client_for(self.vp)
        self.top(50)

    def give(self, **kw):
        for k, x in kw.items():
            setattr(self.right, k, x)
        self.right.save()

    def test_special_products(self):
        Product.objects.filter(pk=self.beer.pk).update(level=2)
        self.assertEqual(self.sell(client=self.v).status_code, 403)
        self.assertEqual(self.post("groupe/debucquer", self.v, accounts=[self.a.pk], product=self.beer.pk).status_code, 403)
        url = f"{U}produits/{self.beer.pk}"
        self.assertEqual(self.v.patch(url, {"level": 0}, format="json").status_code, 403)  # sinon il suffirait de le baisser
        self.give(level=2)
        self.assertEqual(self.sell(client=self.v).status_code, 201)
        self.assertEqual(self.v.patch(url, {"level": 3}, format="json").status_code, 403)
        self.assertEqual(self.v.patch(url, {"level": 1}, format="json").data["level"], 1)

    def test_balance_actions_open_with_the_level(self):
        def codes():
            return [self.post("recharger", self.v, account=self.a.pk, amount="1", method="cash").status_code,
                    self.post("don", self.v, account=self.a.pk, to=self.b.pk, amount="1").status_code,
                    self.post("corriger", self.v, account=self.a.pk, amount="1", reason="x").status_code,
                    self.post("groupe", self.v, accounts=[self.a.pk], amount="1", reason="x").status_code]

        self.assertEqual(codes(), [403] * 4)
        self.give(level=2)
        self.assertEqual(codes(), [201, 403, 403, 403])
        self.give(level=3)
        self.assertEqual(codes(), [201] * 4)
        self.assertEqual(self.v.patch(U + "degres", {"topup": 0}, format="json").status_code, 403)
        r = self.c.patch(U + "degres", {"topup": 4, "gift": 3}, format="json")
        self.assertEqual([x["level"] for x in r.data], [4, 3, 3])
        self.assertEqual(codes(), [403, 201, 201, 201])
        self.assertEqual(self.c.patch(U + "degres", {"topup": 9}, format="json").status_code, 400)
        self.give(perms=["stats"])  # le degré ne donne rien à quelqu'un qui ne débucque pas
        self.assertEqual(codes(), [403] * 4)

    def test_cost_and_margin_are_for_treasurers(self):
        self.give(perms=["debit", "products", "stats"])
        k = f"entity={self.kfet.pk}"
        self.sell()
        self.post("appros", lines=[{"product": self.beer.pk, "quantity": 7, "total": "14"}])

        def seen():
            get = lambda path: self.v.get(f"{U}{path}?{k}")  # noqa: E731
            product = next(p for p in get("produits").data["products"] if p["id"] == self.beer.pk)
            files = [b"".join(get(f"export/{x}").streaming_content).decode() for x in ("produits", "ventes")]
            return (product["cost"], get("stats").data["margin"], get("appros").data[0]["total"], "revient" in files[0], "Marge" in files[1],
                    *(get(x).status_code for x in ("bilan", "mois", "export/appros", "export/fiche-mensuelle")))

        self.assertEqual(seen(), (None, None, None, False, False, 403, 403, 403, 403))
        url = f"{U}produits/{self.beer.pk}"
        self.assertEqual(self.v.patch(url, {"cost": "1"}, format="json").status_code, 403)
        self.assertIsNone(self.v.patch(url, {"name": "Pinte"}, format="json").data["cost"])
        lines = [{"product": self.beer.pk, "quantity": 1, "total": "2"}]
        self.assertEqual(self.post("appros", self.v, margin="10", lines=lines).status_code, 403)
        self.give(perms=["stats", "products", "treasury"])
        self.assertEqual(seen(), ("2.00", "1.50", "14.00", True, True, 200, 200, 200, 200))
        self.give(perms=["admin"])
        self.assertIn("treasury", self.v.get(U + "session").data["entities"][0]["perms"])


class ProductTests(Base):
    def test_supply_with_vat_and_margin(self):
        r = self.post("appros", supplier="Metro", vat="20", margin="10",
                      lines=[{"product": self.beer.pk, "quantity": 7, "total": "14"}], expense="3")
        self.assertEqual((r.status_code, r.data["total"]), (201, "19.80"))
        self.beer.refresh_from_db()
        # 14 € HT = 16,80 € TTC pour 7 : 2,40 € pièce, 2,64 € avec la marge ; 3 restaient à 2,50 €.
        self.assertEqual((self.beer.stock, self.beer.cost, self.beer.price), (10, D("2.4000"), D("2.60")))
        self.assertEqual(self.post("appros", lines=[]).status_code, 400)

    def test_product_form(self):
        r = self.post("produits", category=self.cat.pk, name="Demi", code="b16", price="1,50", stock="")
        self.assertEqual((r.status_code, r.data["code"], r.data["price"], r.data["stock"]), (201, "B16", "1.50", None))
        for bad in ({"code": "16"}, {"code": "B 1"}, {"code": "B1"}, {"level": 6}, {"price": "-1"}, {"stock": -4}, {"name": ""}):
            self.assertEqual(self.c.patch(f"{U}produits/{r.data['id']}", bad, format="json").status_code, 400, bad)

    def test_account_form(self):
        r = self.post("pg", bucque="Nouveau", phone="0600000000")
        self.assertEqual(r.status_code, 201)
        self.top(5)
        self.assertEqual(self.c.patch(f"{U}pg/{self.a.pk}", {"archived": True}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(f"{U}pg/{self.b.pk}", {"archived": True}, format="json").status_code, 200)
        self.assertEqual(self.sell(account=self.b).status_code, 400)

    def test_chrono(self):
        url = f"pg/{self.a.pk}/chrono"
        self.assertEqual(self.post(url, seconds="12,5").data["chrono"], "12.50")
        self.assertEqual(self.post(url, seconds="13").status_code, 400)
        self.assertEqual(self.post(url, seconds="9.8").status_code, 200)


class MarketTests(Base):
    def setUp(self):
        super().setUp()
        self.others = [Product.objects.create(category=self.cat, name=f"P{i}", price=D("2")) for i in range(3)]
        self.top(100)

    def open(self, **kw):
        items = [{"product": p.pk} for p in [self.beer, *self.others]]
        return self.post("bourse", items=items, **kw)

    def test_buying_moves_prices(self):
        r = self.open(sensitivity=10, max_step="0.40", down_ratio="0.75", splash=3, krach_chance=0)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.open().status_code, 400)  # une seule à la fois
        self.assertEqual(self.sell(items=[{"product": self.beer.pk, "quantity": 2, "price": "2.50"}]).status_code, 201)
        m = self.c.get(f"{U}bourse?entity={self.kfet.pk}").data["market"]
        prices = {i["name"]: i["price"] for i in m["items"]}
        self.assertEqual(prices, {"Pinte": "2.70", "P0": "1.95", "P1": "1.95", "P2": "1.95"})
        # Prix vu à l'écran dépassé : refus, rien n'est débité.
        r = self.sell(items=[{"product": self.beer.pk, "quantity": 1, "price": "2.50"}])
        self.assertEqual((r.status_code, r.data["code"]), (400, "price"))
        t = self.sell().data["ticket"]
        self.assertEqual(t["amount"], "-2.70")
        self.assertEqual(self.c.get(f"{U}bourse?entity={self.kfet.pk}").data["market"]["pot"], "0.20")
        self.post(f"operations/{t['id']}/annuler")
        self.assertEqual(self.c.get(f"{U}bourse?entity={self.kfet.pk}").data["market"]["pot"], "0.00")
        # Le prix de la carte n'a pas bougé, et revient à l'arrêt.
        self.c.delete(f"{U}bourse?entity={self.kfet.pk}")
        self.assertEqual(self.sell().data["ticket"]["amount"], "-2.50")

    def test_limits_and_krach(self):
        self.open(sensitivity=10, max_step="50", splash=1, krach_chance=100, krach_pot="1")
        for _ in range(3):
            self.assertEqual(self.sell(items=[{"product": self.beer.pk, "quantity": 9}]).status_code, 201)
        m = Market.objects.get()
        beer = m.items.get(product=self.beer)
        self.assertEqual(beer.price, D("5.00"))  # le double au plus
        self.assertTrue(all(i.low <= i.price <= i.high for i in m.items.all()))
        self.assertIsNone(m.krach_at)
        Market.objects.update(cycle_start=timezone.now() - timedelta(seconds=999))
        market.advance(self.kfet)
        m.refresh_from_db()
        self.assertIsNotNone(m.krach_at)
        self.assertTrue(all(i.price == i.low for i in m.items.all()))

    def test_manual_krach_and_bad_settings(self):
        self.assertEqual(self.post("bourse/krach").status_code, 400)
        for bad in ({"sensitivity": 11}, {"down_ratio": "2"}, {"interval": 1}, {"items": [{"product": self.beer.pk}]},
                    {"items": [{"product": self.beer.pk, "low": "3"}, {"product": self.others[0].pk}]},
                    {"items": [{"product": self.beer.pk}, {"product": self.free.pk}]}):
            data = {"items": [{"product": self.beer.pk}, {"product": self.others[0].pk}], **bad}
            self.assertEqual(self.post("bourse", **data).status_code, 400, bad)
        self.open()
        r = self.post("bourse/krach")
        self.assertEqual(r.data["market"]["krach_ago"], 0)


class StatsTests(Base):
    def test_stats_and_accounting(self):
        self.top(20)
        self.sell(items=[{"product": self.beer.pk, "quantity": 2}])
        t = self.sell().data["ticket"]["id"]
        self.post(f"operations/{t}/annuler")
        self.post("appros", lines=[], expense="3")
        s = self.c.get(U + "stats?days=7").data
        self.assertEqual((D(s["total"]), s["sales"], s["margin"]), (D(5), 1, "3.00"))
        self.assertEqual(s["by_proms"][0]["accounts"][0]["name"], "Clio")
        self.assertEqual(sum(D(h["amount"]) for h in s["per_hour"]), D(5))
        e = next(x for x in self.c.get(U + "bilan").data["entities"] if x["name"] == "Kfet")
        self.assertEqual((D(e["sales"]), D(e["topups"]), D(e["profit"])), (D(5), D(20), D(2)))
        self.assertEqual(self.c.get(U + "stats?from=2020-01-01&to=2026-01-01").status_code, 400)
        self.assertEqual(self.c.get(f"{U}pg/{self.a.pk}/stats").status_code, 200)

    def meal(self, total):
        url = f"repas/{self.post('repas', title='Raclette', total=total).data['id']}"
        self.post(f"{url}/inscrits", accounts=[self.a.pk])
        self.assertEqual(self.post(f"{url}/cloturer", guests=[self.a.pk], total=total).status_code, 200)

    def test_month_sheet(self):
        self.top(20)
        self.sell()
        self.post("corriger", account=self.a.pk, amount="2", reason="x")
        self.post("appros", lines=[], expense="3")
        self.meal("4")
        old = timezone.now() - timedelta(days=62)
        with mock.patch("django.utils.timezone.now", return_value=old):
            self.post("appros", lines=[], expense="1500")
            self.sell()
        rows = [r for r in self.c.get(U + "mois").data["rows"] if r["id"] == self.kfet.pk]
        self.assertEqual([r["month"] for r in rows], [timezone.localtime(d).strftime("%Y-%m") for d in (timezone.now(), old)])
        now = {k: D(rows[0][k]) for k in ("sales", "meals", "topups", "adjustments", "supplies", "profit")}
        self.assertEqual(now, {"sales": D("6.5"), "meals": D(4), "topups": D(20), "adjustments": D(2), "supplies": D(3),
                               "profit": D("3.5")})
        self.assertEqual((D(rows[1]["supplies"]), D(rows[1]["sales"])), (D(1500), D("2.5")))
        month = rows[0]["month"]
        only = self.c.get(f"{U}mois?from={month}&to={month}&entity={self.kfet.pk}").data["rows"]
        self.assertEqual(only, rows[:1])
        self.assertEqual(self.c.get(U + "mois?from=2010-01").status_code, 400)

    def test_exports(self):
        self.a.bucque = "=cmd()"
        self.a.save()
        self.top(20)
        self.sell()
        self.post("appros", lines=[{"product": self.beer.pk, "quantity": 7, "total": "14"}], expense="3")
        self.meal("4")
        self.assertEqual({x["key"] for x in self.c.get(U + "export").data}, set(exports.EXPORTS))
        for what in exports.EXPORTS:
            r = self.c.get(f"{U}export/{what}")
            self.assertEqual(r.status_code, 200, what)
            rows = list(csv.reader(io.StringIO(b"".join(r.streaming_content).decode()), delimiter=";"))
            self.assertGreaterEqual(len(rows), 1 if what == "negats" else 2, what)
            self.assertEqual({len(x) for x in rows}, {len(rows[0])}, what)
            self.assertFalse(any(c.startswith("=") for x in rows for c in x), what)
            self.assertEqual(len(self.c.get(f"{U}export/{what}?sortie=json").json()), len(rows) - 1, what)
        self.assertEqual(self.c.get(U + "export/x").status_code, 404)
        self.assertIn(";1;2,50;1,00;1,50", b"".join(self.c.get(U + "export/ventes").streaming_content).decode())
        self.assertEqual(self.c.get(U + "export/ventes?sortie=json").json()[0]["Montant"], 2.5)

    def test_export_keys(self):
        made = self.post("cles", name="Compta").data
        self.assertNotIn("value", self.c.get(U + "cles").data[0])
        self.assertNotIn(made["value"], str(ApiKey.objects.values()))
        script = APIClient(HTTP_AUTHORIZATION=f"Bearer {made['value']}")
        self.assertIn("B1", [p["Code"] for p in script.get(U + "export/produits?sortie=json").json()])
        self.assertIn("Compta", AuditLog.objects.first().detail)
        self.assertIsNotNone(self.c.get(U + "cles").data[0]["used_at"])
        for path in ("session", "pg", "cles", "export", "mois"):  # elle ne sert qu'à lire les exports
            self.assertIn(script.get(U + path).status_code, (401, 403), path)
        self.assertEqual(script.post(U + "export/pg").status_code, 405)
        self.assertIn(self.post("debucquer", script, account=self.a.pk).status_code, (401, 403))
        self.assertIn(APIClient(HTTP_AUTHORIZATION="Bearer faux").get(U + "export/pg").status_code, (401, 403))
        with mock.patch("caisse.access._in_groups", return_value=False):  # son propriétaire n'a plus de droits
            self.assertEqual(script.get(U + "export/pg").status_code, 403)
        self.assertEqual(self.c.delete(f"{U}cles/{made['id']}").status_code, 204)
        self.assertIn(script.get(U + "export/pg").status_code, (401, 403))
        self.assertEqual(self.post("cles", name=" ").status_code, 400)

    def test_stories(self):
        r = self.post("histoire", title="2002", body="Le premier programme")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.c.patch(f"{U}histoire/{r.data['id']}", {"body": ""}, format="json").status_code, 400)
        self.assertEqual(self.c.delete(f"{U}histoire/{r.data['id']}").status_code, 204)


class ImportTests(Base):
    def run_import(self, extra=True, **kw):
        with connection.cursor() as cur:
            make_old_kfet(cur, extra)
        with mock.patch.object(db, "TEST_ALIAS", "default"):
            return importer.run(ledger.actor(self.team), **kw)

    def test_copy(self):
        self.top(5)
        self.sell(deliver=True)
        with self.assertRaises(ledger.Refused):  # il y a déjà des opérations
            self.run_import()
        with mock.patch.object(db, "TEST_ALIAS", "default"):
            counts = importer.run(ledger.actor(self.team), reset=True)
        self.assertEqual((counts["accounts"], counts["balance"], counts["products"]), (2, "7.80", 3))
        beer = Product.objects.get(legacy_id=1)
        self.assertEqual((beer.price, beer.stock, beer.code, beer.category.color), (D("2.50"), 3, "B1", "#aa0000"))
        self.assertEqual(Product.objects.get(legacy_id=2).code, "")
        self.assertTrue(Product.objects.get(legacy_id=2).category.kitchen)
        div = Product.objects.get(legacy_id=4)
        self.assertEqual((div.price, div.level), (None, 2))
        z = Account.objects.get(bucque="Zorro")
        self.assertEqual((z.balance, z.debitable, z.negative_since.year, z.chrono), (D("-4.50"), False, 2023, D("12.50")))
        self.assertFalse(Entity.objects.get(name="Wallstreet").active)
        self.assertFalse(Delivery.objects.exists() or Line.objects.exists())

    def test_codes_without_erasing_anything(self):
        """Copie faite sans les GRANT, puis codes et degrés repris une fois les GRANT donnés."""
        with connection.cursor() as cur:
            make_old_kfet(cur)
            cur.execute("INSERT INTO produits VALUES (6, 'Sirop', 1, 1, -1, 0, 'b1', 1, 0), (7, 'Seven', 1, 1, -1, 0, '7up', 1, 0)")
        hidden = {"ref", "prix_fixe", "admin_level", "infos"}
        real = importer._readable
        with mock.patch.object(db, "TEST_ALIAS", "default"):
            with mock.patch.object(importer, "_readable", lambda t, cols: [c for c in real(t, cols) if c not in hidden]):
                importer.run(ledger.actor(self.team), reset=True)
                self.assertFalse(self.c.get(U + "codes").data["readable"]["codes"])
            self.assertEqual(set(Product.objects.values_list("code", flat=True)), {""})
            clio = Account.objects.get(bucque="Clio")
            self.beer = Product.objects.get(name="Pinte")
            self.assertEqual(self.sell(account=clio, entity=self.beer.category.entity_id).status_code, 201)
            Product.objects.filter(name="Seven").update(code="S7")
            look = self.c.get(U + "codes").data
            self.assertEqual((look["codes"], look["levels"], look["free"], look["kitchen"], look["hidden"]), (2, 1, 1, 1, 1))
            self.assertEqual({r["product"] for r in look["refused"]}, {"Croque", "Sirop"})
            self.assertEqual(Product.objects.exclude(code="").count(), 1)  # l'aperçu n'écrit rien
            self.assertEqual(self.c.post(U + "codes").status_code, 200)
            self.assertEqual(self.c.post(U + "codes").data["codes"], 0)
        codes = dict(Product.objects.values_list("name", "code"))
        self.assertEqual((codes["Pinte"], codes["Seven"], codes["Divers"]), ("B1", "S7", "D"))
        div = Product.objects.get(name="Divers")
        self.assertEqual((div.price, div.level), (None, 2))
        self.assertFalse(Product.objects.get(name="Liquide").active)  # une recharge, pas un produit
        self.beer.refresh_from_db()
        self.assertEqual((self.balance(clio), self.beer.stock), (D("9.80"), 2))

    @mock.patch.dict("django.conf.settings.CAISSE", {"TEST_MODE": False})
    def test_no_copy_once_live(self):
        with self.assertRaises(ledger.Refused):
            self.run_import(reset=True)
        self.assertTrue(Account.objects.filter(pk=self.a.pk).exists())


class AdminSiteTests(Base):
    def setUp(self):
        super().setUp()
        self.team.is_staff = True
        self.team.save()
        self.client.force_login(self.team)

    def test_database_screens(self):
        self.top(5)
        self.sell()
        for m in ("account", "ticket", "line", "entity", "category", "product", "supply", "market", "right", "story", "auditlog",
                  "meal", "config", "apikey"):
            self.assertEqual(self.client.get(f"/admin/caisse/{m}/").status_code, 200, m)
            self.assertEqual(self.client.get(f"/admin/caisse/{m}/?q=x").status_code, 200, m)
        t = Ticket.objects.first()
        self.assertEqual(self.client.get(f"/admin/caisse/ticket/{t.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/caisse/account/{self.a.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/caisse/ticket/?account__id__exact={self.a.pk}").status_code, 200)
        for m in ("ticket", "supply"):
            self.assertEqual(self.client.get(f"/admin/caisse/{m}/add/").status_code, 403)
        self.assertEqual(self.client.post(f"/admin/caisse/ticket/{t.pk}/delete/", {"post": "yes"}).status_code, 403)
        r = self.client.post("/admin/caisse/ticket/", {"action": "export_csv", "_selected_action": [str(t.pk)]})
        self.assertIn("text/csv", r["Content-Type"])
        self.assertIn("Clio", b"".join(r.streaming_content).decode())

    def test_edit_does_not_touch_balance_or_stock(self):
        self.top(5)
        url = f"/admin/caisse/product/{self.beer.pk}/change/"
        data = {"category": self.cat.pk, "name": "Pinte bio", "code": "B1", "price": "2.50", "cost": "1.0000", "stock": "3",
                "low_stock": "5", "level": "0", "active": "on"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.beer.refresh_from_db()
        self.assertEqual(self.beer.name, "Pinte bio")
        url = f"/admin/caisse/account/{self.a.pk}/change/"
        data = {"bucque": "Clio", "proms": "225", "balance": "999", "archived": "on"}
        self.assertEqual(self.client.post(url, data).status_code, 200)  # refusé : solde non nul
        data.pop("archived")
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.balance(self.a), D("5.00"))

    def test_outsiders_see_nothing(self):
        self.vp.is_staff = True
        self.vp.save()
        self.client.force_login(self.vp)
        self.assertEqual(self.client.get("/admin/caisse/account/").status_code, 403)


@skipUnlessDBFeature("has_select_for_update")
class ConcurrencyTests(TransactionTestCase):
    """Sous PostgreSQL seulement (DATABASE_URL) : plusieurs caisses au même instant."""

    def test_twenty_sales_at_once(self):
        e = Entity.objects.create(name="Kfet")
        c = Category.objects.create(entity=e, name="Bar")
        products = [Product.objects.create(category=c, name=f"P{i}", price=D("1"), stock=100) for i in range(4)]
        a = Account.objects.create(bucque="Clio")
        user = get_user_model().objects.create_user("team")
        now = timezone.now()
        m = Market.objects.create(entity=e, started_at=now, cycle_start=now - timedelta(days=1))
        for p in products:
            m.items.create(product=p, base=1, low="0.50", high=2, price=1)
        same = uuid.uuid4()

        class Rights:
            team = True

            def has(self, *_):
                return True

            def at_register(self, _):
                return True

            def level(self, _):
                return 5

        def one(i):
            try:
                ledger.sale(key=same if i < 5 else uuid.uuid4(), account_id=a.pk, entity=e, rights=Rights(),
                            who=ledger.actor(user), items=[{"product": products[i % 4 if i >= 5 else 0].pk}])
                market.advance(e)
            finally:
                connection.close()

        with ThreadPoolExecutor(10) as pool:
            list(pool.map(one, range(25)))
        self.assertEqual(Ticket.objects.count(), 21)  # les 5 premières demandes sont la même
        self.assertEqual(sorted(Ticket.objects.values_list("seq", flat=True)), list(range(1, 22)))
        self.assertEqual(problems(), [])
        self.assertEqual(sum(Product.objects.values_list("stock", flat=True)), 400 - 21)
