import json
import time
from unittest import mock

import requests
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.base import Identity
from kfet import db
from kfet.tests import make_kfet_schema

from . import client
from .models import RechargeRequest
from .views import parse_amount

SECRET = "0" * 64
CONF = {
    "URL": "http://vm.test/kinapp/recharge.php", "SECRET": SECRET, "TIMEOUT": 5, "PUBLIC_URL": "https://kinapp.test",
    "MIN_CENTS": 100, "MAX_CENTS": 20000, "PRESETS": ["10", "20"], "MAX_PER_10_MIN": 5, "KFET_PRODUCT_IDS": ["3"],
    "REDIRECT_HOSTS": ["helloasso.com", "helloasso-sandbox.com"], "FALLBACK_URL": "https://hello.example",
    "PAYER_ADDRESS": "1 rue du Test", "PAYER_ZIP_CODE": "00000", "PAYER_CITY": "Testville", "PAYER_COUNTRY": "FRA",
}
PAYER_FULL = {"firstName": "Jean", "lastName": "Dupont", "email": "j@x.fr",
              "address": "1 rue du Test", "zipCode": "00000", "city": "Testville", "country": "FRA"}


def vm_answer(status=200, **data):
    r = mock.Mock(status_code=status)
    r.json.return_value = {"ok": True, "redirect_url": "https://www.helloasso.com/checkout/abc",
                           "checkout_intent_id": 456, "order_ref": 789, "payer_prefilled": True} | data
    return r


@override_settings(HELLOASSO_RECHARGE=CONF)
class RechargeTests(TestCase):
    def setUp(self):
        make_kfet_schema()
        cache.clear()
        p = mock.patch.object(db, "TEST_ALIAS", "default")
        p.start()
        self.addCleanup(p.stop)
        self.c = self.client_for()

    def client_for(self, **kw):
        ident = Identity(**{"username": "jdupont", "first_name": "Jean", "last_name": "Dupont", "email": "j@x.fr",
                            "proms": "224", **kw})
        c = APIClient()
        c.force_authenticate(sync_user(ident))
        return c

    def post(self, **data):
        return self.c.post("/api/recharge", {"kfet_user_id": 10, "amount": "20", **data}, format="json")

    def test_parse_amount(self):
        self.assertEqual(parse_amount("20"), 2000)
        self.assertEqual(parse_amount("12,5"), 1250)
        self.assertEqual(parse_amount(" 7.05 € "), 705)
        for bad in ["", "abc", "12,345", "NaN", "1e400", None]:
            self.assertIsNone(parse_amount(bad), bad)

    def test_signature_vector(self):
        # Même vecteur que le test PHP de deploy/helloasso (docs/recharge.md).
        self.assertEqual(client.sign("secret", 1700000000, b'{"a":1}'),
                         "sha256=" + __import__("hmac").new(b"secret", b'1700000000.{"a":1}', "sha256").hexdigest())

    def test_config_shows_my_fiche_and_payer(self):
        r = self.c.get("/api/recharge").json()
        self.assertTrue(r["enabled"])
        self.assertEqual(r["me"]["id"], 10)
        self.assertEqual(r["me"]["balance"], "12.50")
        self.assertEqual(r["payer"], PAYER_FULL)
        self.assertNotIn("blairal", json.dumps(r))

    @override_settings(HELLOASSO_RECHARGE=CONF | {"URL": ""})
    def test_not_configured(self):
        self.assertFalse(self.c.get("/api/recharge").json()["enabled"])
        self.assertEqual(self.post().status_code, 503)

    def test_create_sends_signed_prefilled_request(self):
        with mock.patch.object(requests, "post", return_value=vm_answer()) as post:
            r = self.post(amount="20,50")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["redirect_url"], "https://www.helloasso.com/checkout/abc")
        args, kw = post.call_args
        self.assertEqual(args[0], CONF["URL"])
        self.assertFalse(kw["allow_redirects"])
        body = kw["data"]
        ts = int(kw["headers"]["X-Kinapp-Timestamp"])
        self.assertEqual(kw["headers"]["X-Kinapp-Signature"], client.sign(SECRET, ts, body))
        sent = json.loads(body)
        rid = r.json()["id"]
        self.assertEqual(sent["v"], 1)
        self.assertEqual(sent["request_id"], rid)
        self.assertEqual(sent["amount_cents"], 2050)
        self.assertEqual(sent["kfet_user_id"], 10)
        self.assertNotIn("tel", sent)  # la VM retrouve le PG par son id, plus par téléphone
        self.assertEqual(sent["payer"], PAYER_FULL)
        self.assertEqual(sent["return_url"], f"https://kinapp.test/recharger/retour/{rid}")
        self.assertEqual(sent["back_url"], f"https://kinapp.test/recharger/annule/{rid}")
        req = RechargeRequest.objects.get(pk=rid)
        self.assertEqual((req.status, req.checkout_intent_id, req.order_ref, req.payer_prefilled, req.amount_cents),
                         (RechargeRequest.REDIRECTED, "456", 789, True, 2050))
        self.assertEqual(req.kfet_label, "Zgeg 42 46-224")

    def test_someone_else_can_be_recharged(self):
        # 12 et 13 ont le même téléphone : sans importance, le PG est désigné par son id.
        for kid in (11, 12):
            with mock.patch.object(requests, "post", return_value=vm_answer()) as post:
                r = self.post(kfet_user_id=kid)
            self.assertEqual(r.status_code, 201)
            self.assertEqual(json.loads(post.call_args.kwargs["data"])["kfet_user_id"], kid)

    def test_refuses_non_helloasso_redirect(self):
        for url in ["https://evil.example/helloasso.com", "http://www.helloasso.com/x", "https://helloasso.com.evil.fr/"]:
            with mock.patch.object(requests, "post", return_value=vm_answer(redirect_url=url)):
                r = self.post()
            self.assertEqual(r.status_code, 502, url)
        self.assertEqual(RechargeRequest.objects.filter(status=RechargeRequest.FAILED).count(), 3)

    def test_vm_errors(self):
        with mock.patch.object(requests, "post", side_effect=requests.ConnectionError()):
            self.assertEqual(self.post().status_code, 502)
        with mock.patch.object(requests, "post", return_value=vm_answer(status=401, ok=False, error="signature")):
            r = self.post()
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["fallback_url"], "https://hello.example")

    def test_validation(self):
        with mock.patch.object(requests, "post", return_value=vm_answer()) as post:
            self.assertEqual(self.post(amount="0.50").status_code, 400)
            self.assertEqual(self.post(amount="250").status_code, 400)
            self.assertEqual(self.post(amount="abc").status_code, 400)
            self.assertEqual(self.post(kfet_user_id="x").status_code, 400)
            self.assertEqual(self.post(kfet_user_id=14).status_code, 400)   # fiche supprimée
            self.assertEqual(self.post(kfet_user_id=999).status_code, 400)  # inconnue
        post.assert_not_called()

    def test_rate_limit(self):
        with mock.patch.object(requests, "post", return_value=vm_answer()):
            codes = [self.post().status_code for _ in range(6)]
        self.assertEqual(codes, [201] * 5 + [429])

    def test_status_sees_credit_once(self):
        with mock.patch.object(requests, "post", return_value=vm_answer()):
            a = self.post().json()["id"]
            b = self.post().json()["id"]
        self.assertEqual(self.c.get(f"/api/recharge/{a}").json()["status"], "redirected")
        with connection.cursor() as cur:  # la VM crédite 20 € (produit HelloAsso = 3 dans le test)
            cur.execute("INSERT INTO consos VALUES (100, 10, 10, 3, %s, -20, 1)", [int(time.time())])
        ra = self.c.get(f"/api/recharge/{a}").json()
        self.assertEqual(ra["status"], "credited")
        self.assertEqual(ra["balance"], "12.50")
        # Le même crédit n'est pas attribué deux fois.
        self.assertEqual(self.c.get(f"/api/recharge/{b}").json()["status"], "redirected")

    def test_status_is_private(self):
        with mock.patch.object(requests, "post", return_value=vm_answer()):
            a = self.post().json()["id"]
        other = self.client_for(username="cmartin", first_name="Camille", last_name="Martin", email="c@x.fr")
        self.assertEqual(other.get(f"/api/recharge/{a}").status_code, 404)
        self.assertEqual(other.get("/api/recharge").json()["recent"], [])
