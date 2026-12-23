"""Notes et absences : essais contre un faux Lise (serveur HTTP local, mêmes étapes et mêmes
identifiants JSF que le vrai d'après better-lise). Toutes les données sont inventées."""
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs

from django.conf import settings
from django.core.cache import caches
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.models import Profile
from accounts.providers.base import Identity

from . import coffre, dom, scolarite, ue, views
from .management.commands.ue_import import read_rows
from .models import LiseDevice, Subject

LISE_ID, PASSWORD = "2024-4677", "mdp-ecole-tr0p-bien"

NOTES = [
    ("12/11/2026", "FITE_S7_MDFL_DS1", "Mécanique des fluides - DS1", "14,50", "", "", "DUPONT Jean"),
    ("03/12/2026", "FITE_S7_GIPA_PROJ", "GIPA - Projet", "16", "", "Bon travail &amp; soigné", "MARTIN Anne"),
    ("20/05/2026", "FITE_S6_THER_EXAM", "Thermodynamique - Examen", "8,25", "", "", "DURAND Paul"),
    ("18/05/2026", "FITE_S6_ANS6_ORAL", "Anglais - Oral", "", "Absence excusée", "", "SMITH Ann"),
]
ABSENCES = [
    ("02/12/26", "Non excusé", "2:00", "08:00 - 10:00", "FITE_S7_MECA CM", "DUPONT Jean", "Mécanique des fluides"),
    ("16/10/26", "Maladie", "1:30", "10:15 - 11:45", "FITE_S7_LV1 ED", "SMITH Ann", "Anglais"),
    ("05/10/26", "", "0:30", "13:30 - 14:00", "FITE_S7_GIPA TP", "MARTIN Anne", "GIPA"),
]


def _rows(rows):
    return "".join('<tr class="ui-widget-content">' + "".join(
        f'<td role="gridcell"><span class="ui-column-title">Colonne</span>{c}</td>' for c in r) + "</tr>" for r in rows)


class FakeLise(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.password = PASSWORD
        self.sessions, self.logins, self.down = set(), 0, False
        self.notes, self.absences = NOTES, ABSENCES
        self.page_size = 50
        self.menu_ids = {"notes": ("submenu_47356", "5_0"), "absences": ("submenu_47054", "1_0")}
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def page(self, inner):
        return (f'<html><head><title>Lise</title></head><body><form id="form" name="form" method="post" '
                f'action="/faces/MainMenuPage.xhtml"><input type="hidden" name="form" value="form" />'
                f'<input type="hidden" name="form:idInit" value="webscolaapp.X_1" />'
                f'<input type="hidden" name="form:largeurDivCenter" value="" />{inner}'
                f'<input type="hidden" name="javax.faces.ViewState" value="12:34" /></form></body></html>')

    def home(self):
        menus = "".join(f'<li class="ui-widget ui-menuitem ui-menu-parent {sub}"><a href="#"><span>{label}</span></a></li>'
                        for sub, label in (("submenu_1", "Mon compte"), (self.menu_ids["absences"][0], "Mon assiduité"),
                                           (self.menu_ids["notes"][0], "Ma scolarité")))
        return self.page('<script>chargerSousMenu = function() {PrimeFaces.ab({s:"form:j_idt77",u:"form:sidebar"});}</script>'
                         f'<div id="form:sidebar"><ul>{menus}</ul></div>')

    def table(self, ident, rows, extra=""):
        body = _rows(rows[:self.page_size]) or '<tr class="ui-widget-content ui-datatable-empty-message"><td colspan="7">Aucune absence.</td></tr>'
        return self.page(f'{extra}<div id="{ident}"><table><tbody id="{ident}_data">{body}</tbody></table></div>'
                         f'<script>$(function(){{PrimeFaces.cw("DataTable","w",{{id:"{ident}",paginator:{{rows:{self.page_size},'
                         f'rowCount:{len(rows)},page:0}}}});}});</script>')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body="", status=200, **headers):
        data = body.encode()
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def logged(self):
        m = re.search(r"JSESSIONID=(\w+)", self.headers.get("Cookie", ""))
        return bool(m) and m[1] in self.server.sessions

    def do_GET(self):
        if self.server.down:
            return self.reply(status=503)
        if not self.logged():
            return self.reply(status=302, Location="https://idp.example.org/idp/profile/cas/login")
        self.reply(self.server.home())

    def do_POST(self):
        s = self.server
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode(),
                                             keep_blank_values=True).items()}
        if s.down:
            return self.reply(status=503)
        if self.path == "/login":
            s.logins += 1
            if (form["username"], form["password"]) != (LISE_ID, s.password):
                return self.reply('<form><input type="password" name="password"/></form>')
            sid = f"s{s.logins}"
            s.sessions.add(sid)
            return self.reply(status=302, Location=s.url + "/", Set_Cookie=f"JSESSIONID={sid}; Path=/; HttpOnly")
        if not self.logged():
            return self.reply(status=302, Location="https://idp.example.org/idp/profile/cas/login")
        assert form["javax.faces.ViewState"] and form["form:idInit"]
        partial = '<?xml version="1.0"?><partial-response><changes>%s</changes></partial-response>'
        if "webscolaapp.Sidebar.ID_SUBMENU" in form:
            if form["javax.faces.source"] != "form:j_idt77":
                return self.reply(s.home())
            sub, items = form["webscolaapp.Sidebar.ID_SUBMENU"], ""
            for kind, label in (("notes", "Mes notes"), ("absences", "Mes absences")):
                ident, button = s.menu_ids[kind]
                if ident == sub:
                    items = (f"<li><a href='#' onclick=\"PrimeFaces.addSubmitParam('form',{{'form:sidebar':'form:sidebar',"
                             f"'form:sidebar_menuid':'{button}'}}).submit('form');return false;\"><span>{label}</span></a></li>")
            return self.reply(partial % (f'<update id="form:sidebar"><![CDATA[<ul>{items}</ul>]]></update>'
                                         '<update id="j_id1:javax.faces.ViewState:0"><![CDATA[56:78]]></update>'))
        table = next((k[:-11] for k in form if k.endswith("_pagination")), None)
        if table:
            n = int(form[f"{table}_rows"])
            return self.reply(partial % f'<update id="{table}"><![CDATA[{_rows(s.notes[:n])}]]></update>')
        button = form.get("form:sidebar_menuid")
        if button == s.menu_ids["notes"][1]:
            return self.reply(s.table("form:dataTableFavori", s.notes))
        if button == s.menu_ids["absences"][1]:
            return self.reply(s.table("form:table", s.absences))
        self.reply(s.home())


class ReadTests(SimpleTestCase):
    def rows(self, rows):
        return dom.parse(f"<table>{_rows(rows)}</table>").find_all("tr")

    def test_notes(self):
        d = scolarite.read_notes(self.rows(NOTES))
        self.assertEqual([n["date"] for n in d["items"]], ["2026-12-03", "2026-11-12", "2026-05-20", "2026-05-18"])
        first, last = d["items"][0], d["items"][-1]
        self.assertEqual((first["value"], first["semester"], first["comment"]), (16.0, "S7", "Bon travail & soigné"))
        # Pas de note : la ligne reste, avec sa mention d'absence.
        self.assertEqual((last["value"], last["note"], last["absence"]), (None, "", "Absence excusée"))

    def test_absences(self):
        d = scolarite.read_absences(self.rows(ABSENCES))
        self.assertEqual([a["excused"] for a in d["items"]], [False, True, False])
        self.assertEqual((d["minutes"], d["minutes_unexcused"]), (240, 150))

    def test_unreadable_rows_are_counted(self):
        d = scolarite.read_notes(self.rows([*NOTES, ("bientôt", "a", "b", "c", "", "", "")]))
        self.assertEqual((len(d["items"]), d["skipped"]), (4, 1))

    def test_durations(self):
        for text, expected in {"2:00": 120, "02h30": 150, "2 h": 120, "": 0, "?": 0}.items():
            self.assertEqual(scolarite.minutes(text), expected, text)


class PortalCase(TestCase):
    def setUp(self):
        self.lise = FakeLise()
        self.addCleanup(self.lise.server_close)
        self.addCleanup(self.lise.shutdown)
        conf = override_settings(LISE_PORTAL={**settings.LISE_PORTAL, "URL": self.lise.url}, LISE={**settings.LISE, "ICAL_URL": ""})
        conf.enable()
        self.addCleanup(conf.disable)
        caches["shared"].clear()
        self.addCleanup(caches["shared"].clear)
        self.client = self.login("clio")

    def login(self, username):
        user = sync_user(Identity(username=username))
        Profile.objects.update_or_create(user=user, defaults={"terms_version": settings.KINAPP_LEGAL["TERMS_VERSION"]})
        c = APIClient()
        c.force_login(user)
        c.user = user
        return c

    def connect(self, client=None, password=PASSWORD, remember=True):
        return (client or self.client).post("/api/lise/connect", {
            "lise_id": LISE_ID, "password": password, "remember": remember}, format="json")


class PortalTests(PortalCase):
    def test_full_path(self):
        self.assertFalse(self.client.get("/api/lise/notes").json()["connected"])
        r = self.connect()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Profile.objects.get(user=self.client.user).lise_id, LISE_ID)
        d = self.client.get("/api/lise/notes").json()
        self.assertEqual((d["connected"], d["remembered"], d["page"], d["stale"]), (True, True, None, True))
        r = self.client.post("/api/lise/notes")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.json()["page"]["items"]), 4)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(self.client.post("/api/lise/absences").json()["page"]["minutes_unexcused"], 150)
        self.assertFalse(self.client.get("/api/lise/notes").json()["stale"])
        self.assertEqual(self.lise.logins, 1)  # la session Lise a servi aux deux pages

    def test_expired_session_reconnects_without_asking(self):
        self.connect()
        self.lise.sessions.clear()
        self.assertEqual(self.client.post("/api/lise/notes").status_code, 200)
        self.assertEqual(self.lise.logins, 2)

    def test_password_not_kept_unless_asked(self):
        self.connect(remember=False)
        self.client.post("/api/lise/notes")
        LiseDevice.objects.get()
        request = type("R", (), {"COOKIES": {coffre.COOKIE: self.client.cookies[coffre.COOKIE].value}, "user": self.client.user})
        self.assertEqual(coffre.load(request).data["password"], "")
        self.lise.sessions.clear()
        r = self.client.post("/api/lise/absences")
        self.assertEqual((r.status_code, r.json()["code"]), (401, "lise_login"))
        d = self.client.get("/api/lise/notes").json()  # la copie reste lisible
        self.assertTrue(d["needs_login"])
        self.assertEqual(len(d["page"]["items"]), 4)

    def test_server_alone_cannot_read_the_vault(self):
        cookie = self.connect().cookies[coffre.COOKIE]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.client.post("/api/lise/notes")
        row = LiseDevice.objects.get()
        selector, key = cookie.value.split(".")
        for secret in (PASSWORD, key, "MDFL"):
            self.assertNotIn(secret, row.blob + row.selector)
        request = type("R", (), {"COOKIES": {coffre.COOKIE: f"{selector}.autre-cle"}, "user": self.client.user})
        self.assertIsNone(coffre.load(request))

    def test_other_pg_on_the_same_phone_sees_nothing(self):
        self.connect()
        self.client.post("/api/lise/notes")
        other = self.login("hibou")
        other.cookies[coffre.COOKIE] = self.client.cookies[coffre.COOKIE].value
        d = other.get("/api/lise/notes").json()
        self.assertEqual((d["connected"], d["page"]), (False, None))

    def test_too_many_reads_at_once(self):
        self.connect()
        with views._slot(), views._slot():
            for r in (self.connect(), self.client.post("/api/lise/notes")):
                self.assertEqual((r.status_code, r.json()["code"]), (503, "busy"))
        self.assertEqual(self.client.post("/api/lise/notes").status_code, 200)

    def test_wrong_password_locks_after_three(self):
        for _ in range(3):
            self.assertEqual(self.connect(password="faux").status_code, 400)
        self.assertEqual(self.connect().status_code, 429)
        self.assertEqual(self.lise.logins, 3)
        self.assertEqual(self.connect(self.login("hibou")).status_code, 429)  # même compte Lise visé

    def test_changed_password_is_forgotten_and_never_retried(self):
        self.connect()
        self.lise.sessions.clear()
        self.lise.password = "nouveau"
        for _ in range(3):
            self.assertEqual(self.client.post("/api/lise/notes").status_code, 401)
        self.assertEqual(self.lise.logins, 2)

    def test_lise_down_keeps_password_and_copy(self):
        self.connect()
        self.client.post("/api/lise/notes")
        self.lise.down = True
        self.assertEqual(self.client.post("/api/lise/absences").status_code, 503)
        self.lise.down = False
        self.lise.sessions.clear()
        self.assertEqual(self.client.post("/api/lise/absences").status_code, 200)

    def test_menu_ids_can_change(self):
        self.lise.menu_ids = {"notes": ("submenu_99", "7_2"), "absences": ("submenu_98", "3_1")}
        self.connect()
        self.assertEqual(len(self.client.post("/api/lise/notes").json()["page"]["items"]), 4)
        self.assertEqual(len(self.client.post("/api/lise/absences").json()["page"]["items"]), 3)

    def test_paginated_table_is_read_entirely(self):
        self.lise.page_size = 2
        self.connect()
        page = self.client.post("/api/lise/notes").json()["page"]
        self.assertEqual((len(page["items"]), page["complete"]), (4, True))

    def test_no_absence(self):
        self.lise.absences = []
        self.connect()
        page = self.client.post("/api/lise/absences").json()["page"]
        self.assertEqual((page["items"], page["skipped"], page["complete"]), ([], 0, True))

    def test_unknown_page_is_an_error_not_an_empty_list(self):
        self.lise.menu_ids = {"notes": ("submenu_99", "9_9"), "absences": ("submenu_98", "3_1")}
        self.connect()
        self.lise.home = lambda: self.lise.page("<p>refonte</p>")
        with self.assertLogs("kinapp.lise", "WARNING") as logs:
            self.assertEqual(self.client.post("/api/lise/notes").status_code, 502)
        self.assertNotIn(LISE_ID, " ".join(logs.output))

    def test_forget_and_logout(self):
        self.connect()
        self.client.post("/api/lise/disconnect")
        self.assertFalse(LiseDevice.objects.exists())
        self.connect()
        self.client.post("/api/auth/logout")
        self.assertFalse(LiseDevice.objects.exists())

    def test_expired_device(self):
        self.connect()
        LiseDevice.objects.update(expires=timezone.now())
        self.assertFalse(self.client.get("/api/lise/notes").json()["connected"])
        self.assertFalse(LiseDevice.objects.exists())

    def test_terms_required(self):
        Profile.objects.update(terms_version="")
        self.assertEqual(self.connect().status_code, 403)
        self.assertEqual(self.lise.logins, 0)


def absence(subject, course="", minutes=120, excused=False):
    return {"subject": subject, "course": course, "minutes": minutes, "excused": excused}


@override_settings(LISE={**settings.LISE, "ICAL_URL": ""})
class SeedTests(TestCase):
    """UE livrées avec Kinapp, et noms de cours du vrai Lise (2026-12-23)."""

    def code(self, course, day="2026-11-12", lise_id="2025-1234"):
        a = {**absence("UE Ingénierie", course), "date": day}
        return ue.with_absences({"items": [a], "complete": True, "skipped": 0}, lise_id)["ues"][0]

    def test_real_course_names(self):
        for course, code in {"UEI Réaliser-Système": "RESA", "UEI Concevoir-Système": "COSA", "UEF Energetique": "ENGA",
                             "UEF Maths/Info": "MINA", "UEI Organiser-Excellence Opérationnelle": "GIPA",
                             "PJT Projet": "PJT", "UEL LV1 Anglais": "LV1", "LV2": "LV2", "7GIE2-APE": "APE"}.items():
            self.assertEqual(self.code(course)["code"], code, course)
        u = self.code("UEI Réaliser-Système")
        self.assertEqual((u["total"], u["percent"], u["left"]), (4200, 2.9, 720))

    def test_year_and_semester(self):
        self.assertEqual(self.code("UEI Réaliser-Système", lise_id="2026-1234")["code"], "RESI")
        self.assertEqual(self.code("UEI Réaliser-Système", "2026-03-12")["code"], "RESI")
        self.assertEqual([self.code("7GIE2-APE", d)["semester"] for d in ("2027-01-15", "2027-02-15")], ["S7", "S8"])
        self.assertEqual(self.code("UEI Réaliser-Système", lise_id="2024-1234")["total"], None)

    def test_timetable_beats_the_id(self):
        """Admis en 2A : identifiant de l'année, cours de S7."""
        events = [{"start": "2027-01-04T08:00:00+01:00", "semester": "S7"}]
        with mock.patch.object(ue.lise, "get_events", return_value={"events": events}):
            self.assertEqual(self.code("UEI Réaliser-Système", lise_id="2026-1234")["code"], "RESA")

    def test_two_ues_at_once_stay_unknown(self):
        u = self.code("UEI Concevoir-Système / UEI Réaliser-Système")
        self.assertEqual((u["code"], u["total"]), ("", None))


class UeTests(TestCase):
    def setUp(self):
        Subject.objects.all().delete()  # celles de la migration 0004

    def ues(self, *items, **page):
        d = ue.with_absences({"items": list(items), "complete": True, "skipped": 0, **page})
        return {u["name"]: u for u in d["ues"]}

    def test_percent_and_hours_left(self):
        Subject.objects.create(name="Mécanique des fluides", hours=50)
        u = self.ues(absence("Mécanique des fluides"), absence("mecanique des fluides", minutes=60),
                     absence("Mécanique des fluides", minutes=240, excused=True))["Mécanique des fluides"]
        self.assertEqual((u["minutes"], u["minutes_unexcused"], u["percent"], u["left"]), (420, 180, 6.0, 420))

    def test_limit_exceeded(self):
        Subject.objects.create(name="Anglais", hours=10)
        u = self.ues(absence("Anglais", minutes=150))["Anglais"]
        self.assertEqual((u["percent"], u["left"]), (25.0, -30))

    def test_no_hours_left_when_unsure(self):
        """Jamais « tu peux encore sécher » si une absence manque peut-être au compte."""
        Subject.objects.create(name="Anglais", hours=50)
        self.assertIsNone(self.ues(absence("Anglais"), complete=False)["Anglais"]["left"])
        self.assertIsNone(self.ues(absence("Anglais"), skipped=1)["Anglais"]["left"])
        self.assertIsNone(self.ues(absence("Anglais"), absence("Anglais", minutes=0))["Anglais"]["left"])

    def test_unknown_total(self):
        u = self.ues(absence("UE Ingénierie", "FITE_S7_PHIL CM"))["FITE_S7_PHIL CM"]
        self.assertEqual((u["semester"], u["total"], u["percent"], u["left"]), ("S7", None, None, None))

    def test_matching(self):
        mdsa = Subject.objects.create(name="MDSA - Solides avancés", code="MDSA", semester="GIM2", keywords="mecanique,solide", hours=50)
        mdsi = Subject.objects.create(name="Solides", code="MDSI", semester="GIM1", keywords="mecanique,solide", hours=80)
        subjects = [mdsa, mdsi]
        for course, expected in {"GIM2 Mecanique des solides CM": mdsa, "GIM1 Mecanique des solides TD": mdsi,
                                 "FITE_S7_MDSA_CM": mdsa, "Mecanique des solides": None, "Anglais": None}.items():
            self.assertEqual(ue.match(absence("", course), subjects), expected, course)

    def test_notes_get_their_ue(self):
        Subject.objects.create(name="Mécanique des fluides", code="MDFL", hours=50)
        items = ue.with_notes({"items": [{"code": "FITE_S7_MDFL_DS1"}, {"code": "bizarre"}]})["items"]
        self.assertEqual([(n["ue"], n["ue_name"]) for n in items], [("MDFL", "Mécanique des fluides"), ("", "")])

    def test_import_table(self):
        found, ignored = read_rows([
            ["Heures 2026-2027"], ["Code UE", "Matière", "Semestre", "Total heures"],
            ["MDFL", "Mécanique des fluides", "S7", "50"], ["ANS7", "Anglais", "S7", "22,5 h"],
            ["", "", "", ""], ["X", "Sans heures", "S7", ""], ["ANS7", "Anglais", "S7", "30"]])
        self.assertEqual([(u["code"], u["name"], str(u["hours"])) for u in found],
                         [("MDFL", "Mécanique des fluides", "50.00"), ("ANS7", "Anglais", "22.50")])
        self.assertEqual(len(ignored), 2)
        with self.assertRaises(ValueError):
            read_rows([["a", "b"]])
