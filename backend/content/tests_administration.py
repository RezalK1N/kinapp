"""Page Administration : rôles, canaux, Zidents, suspensions, journal."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from .models import ActionLog, Audience, ChannelGrant, News, PublishRole, RoleRight, Suspension
from .tests import client_for, set_proms, sync_user, MOCK_USERS

# pg est Zident de l'Elec ; zikfet et comm en sont membres ; comm est à Com int.
GROUPS = {"team_elec": {"pg", "zikfet", "comm"}, "com_int": {"comm"}, "team_cercle": {"zikfet"}}


def body(**kw):
    return {"name": "Teams", "color": "#112233", "active": True, "groups": [], "proms": [], "users": [],
            "kinapp_roles": [], "zidents": False, "everyone": False, "perms": [], "rights": [], **kw}


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class AdministrationTests(TestCase):
    def setUp(self):
        self.elec = Audience.objects.create(key="elec", label="Elec", kind="group", value="team_elec",
                                            publisher_users="pg", order=40)
        self.admin = client_for("admin")
        for u in ("pg", "comm", "zikfet"):
            sync_user(MOCK_USERS[u])

    def create(self, client=None, **kw):
        return (client or self.admin).post("/api/administration/roles", body(**kw), format="json")

    def put(self, client, role, **kw):
        return client.put(f"/api/administration/roles/{role}", body(**kw), format="json")

    # --- Accès ---

    def test_only_allowed_people_enter(self, _):
        self.assertEqual(client_for("zikfet").get("/api/administration").status_code, 403)
        data = client_for("pg").get("/api/administration").json()  # Zident : la page, sans rien d'autre
        self.assertEqual((data["perms"], data["roles"], data["channels"], data["groups"]), ([], [], [], []))
        data = self.admin.get("/api/administration").json()
        self.assertEqual(data["perms"], ["channels", "log", "pin", "roles", "suspend", "votes"])
        self.assertEqual([r["name"] for r in data["roles"] if r["locked"]], ["Admins"])
        for url in ("roles", "canaux"):
            for u in ("pg", "comm", "zikfet"):
                self.assertEqual(client_for(u).post(f"/api/administration/{url}", body(), format="json").status_code, 403)
        for u in ("pg", "comm", "zikfet"):
            for url in ("journal", "pg?q=a", "pg/admin"):
                self.assertEqual(client_for(u).get(f"/api/administration/{url}").status_code, 403, (u, url))
            self.assertEqual(client_for(u).post("/api/administration/pg/zikfet/suspension", {}, format="json").status_code, 403)

    def test_admin_checked_live_in_ldap(self, _):
        from django.conf import settings

        conf = {**settings.LDAP, "URI": "ldap://192.0.2.1", "GROUP_ROLE_MAP": {"team_rezal": "admin|rezal", "zt_cercle": "zio"}}
        with override_settings(LDAP=conf):  # admin d'après sa dernière connexion, mais plus dans le groupe
            self.assertEqual(self.admin.get("/api/administration").status_code, 403)
            for group in ("team_rezal", "zt_cercle"):  # le ZiO est admin aussi
                with mock.patch("content.audiences.ldap_groups", return_value={**GROUPS, group: {"admin"}}):
                    self.assertEqual(self.admin.get("/api/administration").status_code, 200, group)
            with mock.patch("content.audiences.ldap_groups", return_value={}):  # LDAP en panne : dernier rôle connu
                self.assertEqual(self.admin.get("/api/administration").status_code, 200)

    # --- Rôles ---

    def test_role_by_group_person_and_proms(self, _):
        rights = [{"target": "all", "audience": None, "level": 2}]
        self.assertEqual(self.create(name="G", groups=["team_elec"], rights=rights).status_code, 201)
        me = client_for("zikfet").get("/api/me").json()
        self.assertIn({"name": "G", "why": "groupe team_elec"}, me["role_sources"])

        r = self.create(name="P", users=["zikfet"], perms=["log"])
        self.assertEqual(r.json()["users"][0]["by"], "Rézal")
        self.assertIn({"name": "P", "why": "ajouté à la main par Rézal"}, client_for("zikfet").get("/api/me").json()["role_sources"])
        self.assertEqual(client_for("zikfet").get("/api/administration/journal").status_code, 200)

        self.create(name="224", proms=["224"])
        self.assertIn({"name": "224", "why": "prom's 224"}, client_for("zikfet").get("/api/me").json()["role_sources"])

    def test_own_proms_edit_gives_no_role(self, _):
        self.create(name="225", proms=["225"], perms=["log"])
        set_proms("zikfet", "225")  # saisie dans le Profil : ne compte pas
        self.assertEqual(client_for("zikfet").get("/api/administration/journal").status_code, 403)

    def test_infos_and_agenda_split(self, _):
        self.create(name="Agenda", users=["pg"], rights=[{"target": "all", "audience": None, "level": 0, "event_level": 2}])
        PublishRole.objects.filter(name="Zidents").update(active=False)
        c = client_for("pg")
        me = c.get("/api/me").json()
        self.assertEqual((me["can_post_info"], me["can_publish"]), (False, True))
        self.assertEqual((me["everyone_mode"], me["event_everyone_mode"]), (None, "publish"))
        self.assertEqual(c.post("/api/news", {"title": "x"}, format="json").status_code, 403)
        r = c.post("/api/events", {"title": "x", "start": "2030-01-10T20:00", "audiences": ["tous"]}, format="json")
        self.assertEqual((r.status_code, r.json()["status"]), (201, "published"))

    def test_locked_role_and_invalid_input(self, _):
        locked = PublishRole.objects.get(locked=True).pk
        self.assertEqual(self.put(self.admin, locked, name="x").status_code, 403)
        self.assertEqual(self.admin.delete(f"/api/administration/roles/{locked}").status_code, 403)
        right = {"target": "all", "audience": None, "level": 1}
        for bad in ({"name": ""}, {"name": "com INT"}, {"groups": ["inconnu"]}, {"users": ["inconnu"]}, {"proms": ["26"]},
                    {"perms": ["tout"]}, {"kinapp_roles": ["admin"]}, {"color": "red"}, {"everyone": True, "perms": ["roles"]},
                    {"rights": [{**right, "level": 9}]}, {"rights": [right, right]}, {"rights": "x"}, {"users": "pg"},
                    {"rights": [{"target": "audience", "audience": "inconnu", "level": 1}]}):
            self.assertEqual(self.create(**bad).status_code, 400, bad)
        self.assertFalse(ActionLog.objects.exists())  # refusé = rien d'enregistré ni de journalisé

    def test_nobody_gives_a_right_he_does_not_have(self, _):
        everyone = [{"target": "all", "audience": None, "level": 1}]
        role = self.create(name="Chef", users=["zikfet"], perms=["roles"], rights=everyone).json()["id"]
        PublishRole.objects.filter(name="Bureau et admins").delete()
        c = client_for("zikfet")
        self.assertEqual(self.create(c, name="Petit", users=["pg"], rights=everyone).status_code, 201)
        for more in ({"perms": ["suspend"]}, {"rights": [{**everyone[0], "level": 2}]},
                     {"rights": [{**everyone[0], "event_level": 3}]}, {"rights": [{"target": "proms", "audience": None, "level": 1}]}):
            self.assertEqual(self.create(c, name="Trop", **more).status_code, 403, more)
        self.assertFalse(PublishRole.objects.filter(name="Trop").exists())
        # ni entrer dans un rôle plus fort, ni le vider, ni se rajouter des droits
        com = PublishRole.objects.get(name="Com int").pk
        self.assertEqual(self.put(c, com, name="Com int", users=["zikfet"]).status_code, 403)
        self.assertEqual(c.delete(f"/api/administration/roles/{com}").status_code, 403)
        self.assertEqual(self.put(c, role, name="Chef", users=["zikfet"], perms=["roles", "log"], rights=everyone).status_code, 403)

    def test_log_says_what_changed(self, _):
        role = self.create(name="Teams", users=["pg"]).json()["id"]
        self.put(self.admin, role, name="Teams", users=[], proms=["226"], perms=["pin"],
                 rights=[{"target": "proms", "audience": None, "level": 1, "event_level": 2}])
        text = self.admin.get("/api/administration/journal").json()["items"][0]["text"]
        for part in ("« Teams »", "+ prom's 226", "− PG pg", "proposer (infos), publier (agenda)", "+ épingler"):
            self.assertIn(part, text)
        n = ActionLog.objects.count()
        self.put(self.admin, role, name="Teams", proms=["226"], perms=["pin"],
                 rights=[{"target": "proms", "audience": None, "level": 1, "event_level": 2}])
        self.assertEqual(ActionLog.objects.count(), n)  # rien n'a changé

    # --- Canaux et associations ---

    def test_channels(self, _):
        post = lambda **d: self.admin.post("/api/administration/canaux", d, format="json")  # noqa: E731
        self.assertEqual(post(kind="proms", value="227").json()["label"], "Prom's 227")
        for bad in ({"kind": "proms", "value": "227"}, {"kind": "proms", "value": "x"}, {"kind": "group", "value": "inconnu", "label": "X"}, {}):
            self.assertEqual(post(**bad).status_code, 400, bad)
        r = self.admin.patch("/api/administration/canaux/elec", {"zidents": ["zikfet"], "active": False}, format="json")
        self.assertEqual([z["username"] for z in r.json()["zidents"]], ["zikfet"])
        self.assertFalse(r.json()["active"])
        self.assertEqual(self.admin.patch("/api/administration/canaux/225", {"zidents": ["pg"]}, format="json").status_code, 400)

    def test_zident_manages_only_his_association(self, _):
        c, url = client_for("pg"), "/api/administration/associations/elec"
        self.assertEqual([m["username"] for m in c.get(url).json()["members"] if m["zident"]], ["pg"])
        self.assertEqual(client_for("zikfet").get(url).status_code, 404)
        self.assertEqual(c.get("/api/administration/associations/cercle").status_code, 404)
        self.assertEqual(c.get("/api/administration/associations/225").status_code, 404)
        self.assertEqual(c.patch(url, {"username": "zikfet", "level": 1}, format="json").status_code, 200)
        for bad in ({"username": "zikfet", "level": 3}, {"username": "admin", "level": 1}, {"username": "pg", "level": 0}):
            self.assertEqual(c.patch(url, bad, format="json").status_code, 400, bad)
        # le membre propose, et son Zident valide
        r = client_for("zikfet").post("/api/news", {"title": "Montage", "audiences": ["elec"]}, format="json")
        self.assertEqual(r.json()["status"], "pending")
        r = c.post(f"/api/news/{r.json()['id']}/review", {"decision": "accept"}, format="json")
        self.assertEqual(r.json()["status"], "published")
        # sorti du groupe LDAP : l'autorisation ne compte plus
        with mock.patch("content.audiences.ldap_groups", return_value={"team_elec": {"pg"}}):
            self.assertEqual(client_for("zikfet").post("/api/news", {"title": "x", "audiences": ["elec"]}, format="json").status_code, 400)
        c.patch(url, {"username": "zikfet", "level": 0}, format="json")
        self.assertFalse(ChannelGrant.objects.exists())

    def test_log_hides_association_titles(self, _):
        n = News.objects.create(title="Secret", author=sync_user(MOCK_USERS["zikfet"]), status="pending")
        n.audiences.set([self.elec])
        client_for("pg").post(f"/api/news/{n.pk}/review", {"decision": "refuse", "note": "non"}, format="json")
        text = ActionLog.objects.get().text
        self.assertIn("a refusé l'info de", text)
        self.assertNotIn("Secret", text)

    # --- Suspensions ---

    def test_suspension(self, _):
        url = "/api/administration/pg/comm/suspension"
        day = (timezone.localdate() + timedelta(days=3)).isoformat()
        for bad in ({}, {"until": day}, {"until": "2020-01-01", "reason": "x"}, {"until": "2026-02-31", "reason": "x"}, {"until": "2099-01-01", "reason": "x"}):
            self.assertEqual(self.admin.post(url, bad, format="json").status_code, 400, bad)
        self.assertEqual(self.admin.post(url, {"until": day, "reason": "Spam"}, format="json").status_code, 201)
        c = client_for("comm")
        me = c.get("/api/me").json()
        self.assertEqual((me["can_post_info"], me["can_review"], me["admin_perms"], me["suspension"]["reason"]), (False, False, [], "Spam"))
        self.assertEqual(c.post("/api/news", {"title": "x"}, format="json").status_code, 403)
        r = c.post("/api/events", {"title": "perso", "start": "2030-01-10T20:00"}, format="json")
        self.assertEqual((r.status_code, r.json()["only_author"]), (201, True))  # l'agenda perso reste
        self.assertEqual(self.admin.get("/api/administration/pg/comm").json()["suspension"]["by"], "Rézal")
        self.assertEqual(self.admin.delete(url).status_code, 204)
        self.assertEqual(client_for("comm").post("/api/news", {"title": "x"}, format="json").status_code, 201)
        Suspension.objects.update(lifted_at=None, until=timezone.now() - timedelta(minutes=1))  # terminée
        self.assertEqual(client_for("comm").post("/api/news", {"title": "x"}, format="json").status_code, 201)

    def test_suspended_zident_manages_nothing(self, _):
        Suspension.objects.create(user=sync_user(MOCK_USERS["pg"]), until=timezone.now() + timedelta(days=1), reason="x")
        self.assertEqual(client_for("pg").get("/api/administration/associations/elec").status_code, 404)

    def test_admins_cannot_be_suspended(self, _):
        day = timezone.localdate().isoformat()
        self.create(name="Modo", users=["comm"], perms=["suspend"])
        c = client_for("comm")
        for who in ("admin", "comm"):
            self.assertEqual(c.post(f"/api/administration/pg/{who}/suspension", {"until": day, "reason": "x"}, format="json").status_code, 400)

    def test_person_and_search(self, _):
        data = self.admin.get("/api/administration/pg/pg").json()
        self.assertEqual([(r["name"], r["why"]) for r in data["roles"]], [("Zidents", "Zident de Elec")])
        self.assertIn({"key": "elec", "label": "Elec", "level": "review", "event_level": "review", "by": "Zidents"}, data["rights"])
        self.assertTrue(data["can_suspend"])
        self.assertEqual(self.admin.get("/api/administration/pg/inconnu").status_code, 404)
        r = self.admin.get("/api/administration/pg?q=zgeg")
        self.assertEqual([p["username"] for p in r.json()], ["pg"])
        self.assertNotIn("06 00", r.content.decode())
        self.assertEqual(self.admin.get("/api/administration/pg?q=").json(), [])

    def test_purge_log(self, _):
        from . import log

        user = sync_user(MOCK_USERS["admin"])
        log.add(user, "vieux")
        ActionLog.objects.update(at=timezone.now() - timedelta(days=400))
        log.add(user, "récent")
        log.purge()
        self.assertEqual([x.text for x in ActionLog.objects.all()], ["récent"])

    def test_admin_role_does_not_open_the_cercle(self, _):
        cercle = Audience.objects.get(key="cercle")
        n = News.objects.create(title="Cercle", author=sync_user(MOCK_USERS["zikfet"]), status="pending")
        n.audiences.set([cercle])
        self.assertEqual(self.admin.get("/api/news?review=1").json(), [])
        self.assertEqual(self.admin.get(f"/api/news/{n.pk}").status_code, 404)
        self.assertEqual(RoleRight.objects.filter(role__locked=True, target="audience").count(), 0)
