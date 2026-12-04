from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

import requests
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.providers.base import Identity

from . import status

PARIS = ZoneInfo("Europe/Paris")

# Page fictive, même forme que l'index.php du site machines.
PAGE = """<html><head><title>Machines à laver</title></head><body>
<div class="ui very padded segment"><div class="ui three column stackable grid divided">
  <!-- Machine A -->
  <div class="ui column">
    <div class="ui top attached massive yellow label">Machine à laver A</div>
    <img class="ui small centered image" src="img_1.png">
    <div class="ui yellow big label"><div class="ui mini active inline loader"></div>
      Une machine est en cours<br>Elle se terminera vers :
      <div class="ui yellow huge label">{end}</div></div>
  </div>
  <!-- Machine B -->
  <div class="ui column">
    <div class="ui top attached massive green label">Machine à laver B</div>
    <div class="ui green big label"><!-- <i class="check circle icon"></i> --> La machine est disponible</div>
  </div>
  <div class="ui column">
    <div class="ui top attached massive green label">Machine &agrave; laver C</div>
    <div class="ui green big label">La machine est disponible</div>
  </div>
  <!-- Sèche linge -->
  <div class="ui column">
    <div class="ui top attached massive grey label">Sèche linge</div>
    <div class="ui grey big label">La disponibilité du sèche linge ne peut être déterminée</div>
    <br\\>
  </div>
</div></div>
<div class="ui big very padded segment">Interface en cours de développement.</div>
</body></html>"""


def at(h, m):
    return datetime(2026, 12, 4, h, m, tzinfo=PARIS)


class ParseTests(TestCase):
    def test_page_complete(self):
        ms = status.parse(PAGE.format(end="21h15"), now=at(20, 30))
        self.assertEqual([m["id"] for m in ms], ["a", "b", "c", "dryer"])
        a, b, c, dryer = ms
        self.assertEqual((a["state"], a["end"], a["end_passed"]), ("running", "21:15", False))
        self.assertEqual(a["name"], "Machine à laver A")
        self.assertEqual((b["state"], b["end"]), ("available", None))
        self.assertEqual(c["name"], "Machine à laver C")
        self.assertEqual((dryer["kind"], dryer["state"]), ("dryer", "unknown"))

    def test_heure_de_fin_depassee(self):
        a = status.parse(PAGE.format(end="8h53"), now=at(20, 17))[0]
        self.assertEqual((a["end"], a["end_passed"]), ("08:53", True))

    def test_fin_apres_minuit_vue_la_veille(self):
        a = status.parse(PAGE.format(end="0h20"), now=at(23, 40))[0]
        self.assertEqual((a["end"], a["end_passed"]), ("00:20", False))

    def test_fin_juste_avant_minuit_vue_apres(self):
        a = status.parse(PAGE.format(end="23h50"), now=at(0, 10))[0]
        self.assertTrue(a["end_passed"])

    def test_heure_illisible(self):
        a = status.parse(PAGE.format(end="bientôt"), now=at(12, 0))[0]
        self.assertEqual((a["state"], a["end"]), ("running", None))

    def test_page_inattendue(self):
        for html in ["", "<html><body>Maintenance</body></html>", "<div class='column'>Rien</div>", "<<<>>>"]:
            with self.assertRaises(ValueError):
                status.parse(html)


def resp(text, code=200):
    r = requests.Response()
    r.status_code = code
    r._content = text.encode("utf-8")
    r.headers["Content-Type"] = "text/html"
    return r


@override_settings(MACHINES={"URL": "http://10.0.0.27/", "TIMEOUT": 3, "TTL": 60})
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        user = sync_user(Identity(username="zgeg", bucque="Zgeg"))
        self.client.force_authenticate(user)

    def test_connexion_requise(self):
        self.assertIn(APIClient().get("/api/machines").status_code, (401, 403))

    @mock.patch("machines.status.requests.get")
    def test_etat_et_cache(self, get):
        get.return_value = resp(PAGE.format(end="21h15"))
        for _ in range(5):
            r = self.client.get("/api/machines")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["available"])
        self.assertEqual(len(r.data["machines"]), 4)
        self.assertEqual(r.data["machines"][0]["name"], "Machine à laver A")
        self.assertEqual(get.call_count, 1)  # une seule lecture de la page par minute
        self.assertEqual(get.call_args.kwargs["timeout"], 3)

    @mock.patch("machines.status.requests.get", side_effect=requests.Timeout("trop long"))
    def test_site_injoignable(self, get):
        r = self.client.get("/api/machines")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data["available"], r.data["reason"], r.data["machines"]), (False, "unreachable", []))
        self.client.get("/api/machines")
        self.assertEqual(get.call_count, 1)  # l'échec est mis en cache aussi

    @mock.patch("machines.status.requests.get")
    def test_erreur_http_et_html_inattendu(self, get):
        for page in [resp("oups", 502), resp("<html><body>Nouvelle version du site</body></html>")]:
            cache.clear()
            get.return_value = page
            r = self.client.get("/api/machines")
            self.assertEqual((r.status_code, r.data["available"]), (200, False))

    @override_settings(MACHINES={"URL": "", "TIMEOUT": 3, "TTL": 60})
    @mock.patch("machines.status.requests.get")
    def test_non_configure(self, get):
        r = self.client.get("/api/machines")
        self.assertEqual((r.data["available"], r.data["reason"]), (False, "not_configured"))
        get.assert_not_called()
