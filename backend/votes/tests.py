"""Votes : entrée, droit de vote, secret, dépouillement, droits des organisateurs."""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache, caches
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from content.models import ActionLog, Audience, PublishRole
from content.tests import MOCK_USERS, client_for, sync_user

from . import ballot as B
from .models import Attendance, Ballot, Meeting, Participation, Poll

GROUPS = {"team_elec": {"pg", "zikfet"}}


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class VoteTests(TestCase):
    def setUp(self):
        cache.clear()
        caches["shared"].clear()
        for u in ("pg", "comm", "zikfet"):
            sync_user(MOCK_USERS[u])
        self.boss = client_for("admin")
        self.meeting = self.post(self.boss, "votes", {"title": "Élections"})["id"]

    # --- Raccourcis ---

    def post(self, client, url, data=None, status=None):
        r = client.post(f"/api/{url}", data or {}, format="json")
        if status:
            self.assertEqual(r.status_code, status, r.content)
        else:
            self.assertLess(r.status_code, 300, r.content)
        return r.json() if r.content else None

    def start(self):
        self.post(self.boss, f"votes/{self.meeting}/action", {"action": "start"})

    def admit(self, *users):
        for u in users:
            self.post(self.boss, f"votes/{self.meeting}/presents", {"username": u})

    def poll(self, *labels, **kw):
        body = {"title": "Bureau de l'Elec", "association": "Elec", "minutes": 5,
                "options": [{"kind": "person", "label": x} for x in labels or ("Hibou", "Clio")], **kw}
        return self.post(self.boss, f"votes/{self.meeting}/scrutins", body)

    def act(self, poll, action, **kw):
        return self.post(self.boss, f"votes/scrutins/{poll['id']}/action", {"action": action, **kw})

    def unlock(self, user, poll, status=None):
        code = B.current_code(Poll.objects.get(pk=poll["id"]))
        return self.post(client_for(user), f"votes/scrutins/{poll['id']}/code", {"code": code}, status)

    def cast(self, user, poll, *choices, status=None):
        """Vote, après avoir tapé le deuxième code (sans effet si le PG n'y a pas droit)."""
        code = B.current_code(Poll.objects.get(pk=poll["id"]))
        client_for(user).post(f"/api/votes/scrutins/{poll['id']}/code", {"code": code}, format="json")
        return self.post(client_for(user), f"votes/scrutins/{poll['id']}/bulletin", {"choices": list(choices)}, status)

    def seen(self, user):
        return client_for(user).get(f"/api/votes/{self.meeting}").json()

    def code(self):
        return self.boss.get(f"/api/votes/{self.meeting}/code").json()["codes"][0]["code"]

    def count(self, poll):
        self.act(poll, "close")
        return self.act(poll, "count")

    # --- Organisateurs ---

    def test_only_organisers_manage(self, _):
        p = self.poll()
        self.start()
        for u in ("pg", "comm"):
            c = client_for(u)
            self.assertFalse(c.get("/api/votes").json()["can_manage"])
            self.assertEqual(c.get(f"/api/votes/{self.meeting}/gestion").status_code, 403)
            self.assertEqual(c.get(f"/api/votes/{self.meeting}/code").status_code, 403)
            self.assertEqual(c.patch(f"/api/votes/{self.meeting}", {"title": "x"}, format="json").status_code, 403)
            self.assertEqual(c.delete(f"/api/votes/{self.meeting}").status_code, 403)
            self.assertEqual(c.delete(f"/api/votes/{self.meeting}/presents/{u}").status_code, 403)
            self.assertEqual(c.put(f"/api/votes/scrutins/{p['id']}", {}, format="json").status_code, 403)
            for url in ("votes", f"votes/{self.meeting}/action", f"votes/{self.meeting}/presents",
                        f"votes/{self.meeting}/scrutins", f"votes/scrutins/{p['id']}/action"):
                self.post(c, url, {"username": u, "action": "open", "title": "x"}, 403)

    def test_role_gives_the_right_without_opening_administration(self, _):
        PublishRole.objects.create(name="Bureau de vote", users="pg", can_manage_votes=True)
        c = client_for("pg")
        self.assertTrue(c.get("/api/votes").json()["can_manage"])
        self.assertEqual(c.get("/api/administration/pg?q=a").status_code, 200)
        self.assertEqual(c.get("/api/administration/roles").status_code, 405)
        with mock.patch("content.rights.Rights.can_review", return_value=False):
            self.assertEqual(c.get("/api/administration").status_code, 403)

    # --- Entrée ---

    def test_code_then_door_check(self, _):
        self.boss.patch(f"/api/votes/{self.meeting}", {"door_check": True}, format="json")
        c = client_for("pg")
        self.assertEqual(c.get(f"/api/votes/{self.meeting}").status_code, 404)  # brouillon : invisible
        self.start()
        self.post(c, f"votes/{self.meeting}/entree", {"code": "000000" if self.code() != "000000" else "1"}, 400)
        self.assertEqual(self.post(c, f"votes/{self.meeting}/entree", {"code": self.code()}), {"entry": "waiting"})
        p = self.poll()
        self.act(p, "open")
        self.cast("pg", p, status=400)  # le code seul ne suffit pas
        self.admit("pg")
        self.assertEqual(self.seen("pg")["entry"], "in")
        self.assertFalse(Attendance.objects.get().by_hand)
        self.cast("pg", p)

    def test_code_expires_and_tries_are_limited(self, _):
        self.start()
        c, url = client_for("pg"), f"votes/{self.meeting}/entree"
        m = Meeting.objects.get()
        with mock.patch("votes.ballot.time", mock.Mock(time=lambda: 9000.0)):
            old = B.current_code(m)
        with mock.patch("votes.ballot.time", mock.Mock(time=lambda: 9059.0)):
            self.assertEqual(self.post(c, url, {"code": old}), {"entry": "in"})
        Attendance.objects.all().delete()
        with mock.patch("votes.ballot.time", mock.Mock(time=lambda: 9060.0)):
            for _i in range(B.MAX_TRIES):
                self.post(c, url, {"code": old}, 400)
            self.assertIn("Trop de codes", self.post(c, url, {"code": B.current_code(m)}, 400)["detail"])

    def test_closed_doors_leave_only_the_organiser(self, _):
        self.start()
        code = self.code()
        self.post(self.boss, f"votes/{self.meeting}/action", {"action": "close_doors"})
        self.assertEqual(self.boss.get(f"/api/votes/{self.meeting}/code").json()["codes"], [])
        self.post(client_for("pg"), f"votes/{self.meeting}/entree", {"code": code}, 400)
        self.admit("comm")
        self.assertTrue(Attendance.objects.get(username="comm").by_hand)
        self.assertTrue(ActionLog.objects.filter(text__contains="à la main").exists())
        self.assertEqual((self.seen("pg")["present"], self.seen("pg")["by_hand"]), (1, 1))
        self.post(self.boss, f"votes/{self.meeting}/presents", {"username": "inconnu-au-bataillon"}, 400)

    # --- Vote ---

    def test_full_vote_is_secret_until_published(self, _):
        self.start()
        self.admit("pg", "comm", "zikfet")
        p = self.poll()
        hibou, clio = (o["id"] for o in p["options"])
        self.act(p, "open")
        self.cast("pg", p, hibou)
        self.cast("comm", p, hibou)
        self.assertEqual(self.cast("pg", p, clio, status=400)["detail"], "Tu as déjà voté.")
        self.cast("zikfet", p)  # blanc
        # Pendant le vote : le nombre de votants, rien d'autre, même pour l'organisateur.
        r = self.boss.get(f"/api/votes/{self.meeting}/gestion").json()["polls"][0]
        self.assertEqual((len(r["voters"]), r["electors"]), (3, 3))
        self.assertIsNone(r["result"])
        self.assertNotIn("votes", r["options"][0])
        # L'ordre des votes ne se retrouve pas ; le lien avec le bulletin est chiffré, puis détruit.
        self.assertEqual({f.name for f in Ballot._meta.fields}, {"id", "poll", "choices"})
        self.assertEqual({f.name for f in Participation._meta.fields}, {"id", "poll", "username", "envelope"})
        for b in Ballot.objects.all():
            self.assertFalse(Participation.objects.filter(envelope__contains=str(b.pk)).exists())
        r = self.act(p, "close")
        self.assertEqual((r["state"], r["result"]), ("review", None))
        self.assertNotIn("votes", r["options"][0])
        self.assertEqual(self.seen("pg")["polls"][0]["state"], "review")
        done = self.act(p, "count")
        self.assertFalse(Participation.objects.exclude(envelope="").exists())
        self.assertEqual([o["votes"] for o in done["options"]], [2, 0])
        self.assertEqual(done["result"], {"electors": 3, "voters": 3, "ballots": 3, "blank": 1, "removed": 0})
        self.assertFalse(Ballot.objects.exists())
        mine = self.seen("pg")["polls"][0]
        self.assertTrue(mine["voted"])
        self.assertIsNone(mine["result"])
        self.assertNotIn("votes", mine["options"][0])
        self.act(p, "publish")
        self.assertEqual(self.seen("pg")["polls"][0]["options"][0]["votes"], 2)

    def test_second_code_and_doors_shut_when_vote_starts(self, _):
        self.start()
        entry = self.code()
        self.post(client_for("pg"), f"votes/{self.meeting}/entree", {"code": entry})
        p = self.poll()
        self.act(p, "open")
        self.post(client_for("comm"), f"votes/{self.meeting}/entree", {"code": entry}, 400)  # l'amphi a démarré
        self.unlock("comm", p, status=400)  # le deuxième code sans le premier
        url = f"votes/scrutins/{p['id']}"
        c = client_for("pg")
        self.post(c, f"{url}/bulletin", {"choices": []}, 400)  # le premier sans le deuxième
        self.assertFalse(self.seen("pg")["polls"][0]["unlocked"])
        self.assertNotEqual(entry, self.code())
        self.post(c, f"{url}/code", {"code": entry}, 400)
        self.post(c, f"{url}/code", {"code": self.code()}, 200)
        self.assertTrue(self.seen("pg")["polls"][0]["unlocked"])
        self.post(c, f"{url}/bulletin", {"choices": []}, 201)

    def test_remove_absent_vote_before_counting(self, _):
        self.start()
        self.admit("pg", "comm", "zikfet")
        p = self.poll()
        hibou, clio = (o["id"] for o in p["options"])
        self.act(p, "open")
        self.cast("pg", p, hibou)
        self.cast("comm", p, clio)
        self.cast("zikfet", p, clio)
        url = f"/api/votes/scrutins/{p['id']}/votants/comm"
        self.assertEqual(client_for("pg").delete(url).status_code, 403)
        self.act(p, "close")
        self.assertEqual(self.boss.delete(url).status_code, 204)
        self.assertEqual(self.boss.delete(url).status_code, 400)
        r = self.boss.get(f"/api/votes/{self.meeting}/gestion").json()
        self.assertEqual({v["username"] for v in r["polls"][0]["voters"]}, {"pg", "zikfet"})
        self.assertEqual(len(r["attendances"]), 2)
        self.assertTrue(ActionLog.objects.filter(text__contains="a retiré le vote de").exists())
        done = self.act(p, "count")
        self.assertEqual([o["votes"] for o in done["options"]], [1, 1])  # le bulletin de comm, et lui seul
        self.assertEqual((done["result"]["voters"], done["result"]["ballots"], done["result"]["removed"]), (2, 2, 1))
        self.assertEqual(self.boss.delete(url.replace("comm", "pg")).status_code, 400)  # trop tard

    def test_time_runs_out(self, _):
        self.start()
        self.admit("pg", "comm")
        p = self.poll()
        self.act(p, "open")
        self.cast("pg", p, p["options"][0]["id"])
        Poll.objects.update(closes_at=timezone.now() - timedelta(seconds=10))
        self.cast("comm", p, p["options"][0]["id"], status=400)
        self.assertEqual(self.seen("comm")["polls"][0]["state"], "review")
        self.assertEqual(self.act(p, "count")["result"]["voters"], 1)

    def test_bad_ballots(self, _):
        self.start()
        self.admit("pg")
        other = self.poll("X", "Y")
        p = self.poll("A", "B", "C", max_choices=2)
        self.act(p, "open")
        a, b, c = (o["id"] for o in p["options"])
        for bad in ([a, b, c], [a, a], [other["options"][0]["id"]], ["1"], [True]):
            self.cast("pg", p, *bad, status=400)
        self.post(client_for("pg"), f"votes/scrutins/{p['id']}/bulletin", {}, 400)
        self.assertFalse(Participation.objects.exists())
        self.cast("pg", p, a, c)
        self.post(client_for("pg"), f"votes/scrutins/{other['id']}/bulletin", {"choices": []}, 404)  # brouillon

    def test_absent_or_outside_electorate(self, _):
        Audience.objects.create(key="elec", label="Elec", kind="group", value="team_elec")
        self.start()
        self.admit("pg", "comm")
        p = self.poll(electorate=["elec"])
        self.act(p, "open")
        self.assertIn("Elec", self.cast("comm", p, status=400)["detail"])
        self.assertIn("présents", self.cast("zikfet", p, status=400)["detail"])  # membre, mais pas là
        self.cast("pg", p)
        r = self.boss.get(f"/api/votes/{self.meeting}/gestion").json()["polls"][0]
        self.assertEqual((len(r["voters"]), r["electors"]), (1, 1))

    def test_proms_typed_in_profile_gives_no_vote(self, _):
        Audience.objects.update_or_create(key="225", defaults={"label": "225", "kind": "proms", "value": "225"})
        user = sync_user(MOCK_USERS["comm"])
        self.start()
        self.admit("comm")
        p = self.poll(electorate=["225"])
        self.act(p, "open")
        # `client_for` relit niki à chaque connexion : on garde le même PG d'un bout à l'autre.
        c, url = APIClient(), f"votes/scrutins/{p['id']}/bulletin"
        c.force_authenticate(user)
        code = {"code": B.current_code(Poll.objects.get(pk=p["id"]))}
        user.profile.custom_proms, user.profile.kfet_proms = "225", "224"
        user.profile.save()
        self.post(c, url, {"choices": []}, 400)
        user.profile.custom_proms, user.profile.kfet_proms = "", "Bo225"
        user.profile.save()
        self.post(c, f"votes/scrutins/{p['id']}/code", code, 200)
        self.post(c, url, {"choices": []}, 201)

    def test_remote_vote(self, _):
        self.boss.patch(f"/api/votes/{self.meeting}", {"secured": False}, format="json")
        self.start()
        p = self.poll()
        self.act(p, "open")
        self.assertIsNone(self.seen("pg")["entry"])
        self.cast("pg", p)
        self.assertEqual(self.boss.patch(f"/api/votes/{self.meeting}", {"secured": True}, format="json").status_code, 400)
        self.assertIsNone(self.count(p)["result"]["electors"])

    def test_single_candidate_gets_against(self, _):
        self.start()
        self.admit("pg")
        p = self.act(self.poll("Hibou"), "open")
        self.assertEqual([o["label"] for o in p["options"]], ["Hibou", "Contre"])
        self.cast("pg", p, p["options"][1]["id"])
        self.assertEqual(self.count(p)["options"][1]["votes"], 1)
        again = self.act(p, "again")
        self.assertEqual([o["label"] for o in again["options"]], ["Hibou"])
        self.assertEqual(again["state"], "draft")

    def test_cancel_destroys_ballots_and_launched_vote_is_frozen(self, _):
        self.start()
        self.admit("pg")
        p = self.poll()
        self.act(p, "open")
        self.cast("pg", p)
        self.assertEqual(self.boss.put(f"/api/votes/scrutins/{p['id']}", {"title": "x"}, format="json").status_code, 400)
        self.assertEqual(self.boss.delete(f"/api/votes/{self.meeting}").status_code, 400)
        self.post(self.boss, f"votes/{self.meeting}/action", {"action": "end"}, 400)
        self.act(p, "cancel")
        self.assertFalse(Ballot.objects.exists() or Participation.objects.exists())
        self.assertEqual(self.seen("pg")["polls"], [])

    def test_purge_keeps_results(self, _):
        self.start()
        self.admit("pg")
        p = self.poll()
        self.act(p, "open")
        self.cast("pg", p, p["options"][0]["id"])
        self.count(p)
        self.post(self.boss, f"votes/{self.meeting}/action", {"action": "end"})
        self.assertEqual(B.purge(), 0)
        Meeting.objects.update(ended_at=timezone.now() - timedelta(days=31))
        self.assertEqual(B.purge(), 2)
        self.assertEqual(Poll.objects.get().options.first().votes, 1)
