"""Sondages : qui en crée, réponses, anonymat, résultats, accord de Com int avant toute notification."""
import csv
import io
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.views import delete_kinapp_user
from content import rights as content_rights
from content.models import ActionLog, Audience, Suspension
from content.tests import MOCK_USERS, client_for, sync_user
from notifs.models import PushSubscription
from notifs.tests import PUSH_ON, browser_keys

from . import rules
from .models import Response, Survey

# pg est Zident de l'Elec (224) ; zikfet en est membre ; comm est à Com int ; rezal et admin sont admins.
GROUPS = {"team_elec": {"pg", "zikfet"}, "com_int": {"comm"}, "team_cercle": {"rezal"}}
QUESTIONS = [
    {"kind": "single", "title": "Pizza ?", "required": True, "options": [{"label": "Oui"}, {"label": "Non"}]},
    {"kind": "multiple", "title": "Garniture", "options": [{"label": "Chorizo"}, {"label": "Miel"}, {"label": "Thon"}]},
    {"kind": "text", "title": "Une remarque ?"},
    {"kind": "rating", "title": "La dernière était"},
    {"kind": "date", "title": "Quand ?", "options": [
        {"date": "2027-01-16", "start": "20:00", "end": ""}, {"date": "2027-01-15", "start": "18:30", "end": "20:00"}]},
    {"kind": "date", "title": "Ton anniv"},
]


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class SurveyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.elec = Audience.objects.create(key="elec", label="Elec", kind="group", value="team_elec", publisher_users="pg")
        # Le Cercle vient de la migration ; rezal en est Zident.
        Audience.objects.filter(key="cercle").update(publisher_users="rezal")
        self.users = {u: sync_user(MOCK_USERS[u]) for u in ("pg", "comm", "admin", "zikfet", "rezal")}

    # --- Raccourcis ---

    def send(self, user, method, url, data=None, status=None):
        content_rights.forget()
        r = getattr(client_for(user), method)(f"/api/sondages{url}", data or {}, format="json")
        if status:
            self.assertEqual(r.status_code, status, r.content)
        else:
            self.assertLess(r.status_code, 300, getattr(r, "content", ""))
        return r.json() if r.status_code != 204 and "json" in r.get("Content-Type", "") else r

    def make(self, user, *audiences, status=None, **kw):
        body = {"title": "Pizza", "audiences": list(audiences) or ["elec"], "questions": QUESTIONS,
                "closes_at": (timezone.now() + timedelta(days=2)).isoformat(), **kw}
        return self.send(user, "post", "", body, status)

    def reply(self, user, s, status=None, **by_index):
        """reply("pg", s, q0=1) : réponse à la question n° 0."""
        answers = {str(s["questions"][int(k[1:])]["id"]): v for k, v in by_index.items()}
        return self.send(user, "put", f"/{s['id']}/reponse", {"answers": answers}, status)

    def listed(self, user):
        return {x["title"] for x in self.send(user, "get", "")["surveys"]}

    def review(self, user, s, decision, status=None, **kw):
        return self.send(user, "post", f"/{s['id']}/valider", {"decision": decision, **kw}, status)

    def end(self, s):
        Survey.objects.filter(pk=s["id"]).update(closes_at=timezone.now() - timedelta(minutes=1))

    # --- Qui crée, pour qui ---

    def test_com_int_zidents_and_admins_create(self, _):
        self.make("zikfet", status=403)  # simple membre de l'Elec
        self.send("zikfet", "get", "/cibles", status=403)
        self.assertFalse(self.send("zikfet", "get", "")["can_create"])
        for user, target in (("pg", "elec"), ("comm", "tous"), ("comm", "elec"), ("admin", "225"), ("admin", "elec")):
            self.assertEqual(self.make(user, target)["state"], "published", (user, target))
        Suspension.objects.create(user=self.users["pg"], until=timezone.now() + timedelta(days=1), reason="x")
        self.make("pg", status=403)

    def test_zident_proposes_outside_his_boquette(self, _):
        for target in ("tous", "224", "cercle"):
            self.assertEqual(self.make("pg", target)["state"], "pending", target)
        self.assertEqual(self.listed("zikfet"), set())
        modes = {c["key"]: c["mode"] for c in self.send("pg", "get", "/cibles")["channels"]}
        self.assertEqual((modes["elec"], modes["cercle"], modes["224"]), ("publish", "propose", "propose"))

    def test_other_boquette_decided_by_its_zident_or_com_int(self, _):
        s = self.make("pg", "cercle")
        self.send("admin", "get", f"/{s['id']}", status=404)  # les admins ne lisent pas le Cercle
        self.review("pg", s, "accept", status=400)  # pas son propre sondage
        self.review("rezal", s, "accept")
        self.assertIn("Pizza", self.listed("rezal"))
        s = self.make("pg", "cercle")
        self.review("comm", s, "refuse", note="doublon")
        seen = self.send("pg", "get", f"/{s['id']}")
        self.assertEqual((seen["state"], seen["review_note"]), ("refused", "doublon"))
        self.assertNotIn("Pizza", ActionLog.objects.first().text)  # titre d'une boquette caché du journal
        # Corrigé par son auteur, il est proposé de nouveau.
        self.assertEqual(self.send("pg", "patch", f"/{s['id']}", {"title": "Pizza 2"})["state"], "pending")

    def test_only_targets_see_and_answer(self, _):
        s = self.make("pg", "elec")
        self.assertEqual(self.listed("zikfet"), {"Pizza"})
        self.assertEqual(self.listed("comm"), set())
        self.send("comm", "get", f"/{s['id']}", status=404)
        self.reply("comm", s, q0=1, status=404)
        biproms = self.make("comm", "224", "225")
        self.reply("zikfet", biproms, q0=1)
        self.reply("rezal", biproms, q0=1)
        self.reply("admin", biproms, q0=1, status=404)  # 223
        self.make("comm", "224", "elec", status=400)
        self.make("comm", "tous", "224", status=400)

    # --- Réponses ---

    def test_one_answer_editable_until_closing(self, _):
        for anonymous in (False, True):
            s = self.make("pg", anonymous=anonymous)
            self.reply("zikfet", s, q0=1, q1=[1, 3])
            seen = self.reply("zikfet", s, q0=2)
            self.assertEqual(seen["answers"], {str(s["questions"][0]["id"]): 2})
            self.assertTrue(seen["answered"])
            self.assertIsNone(seen["responses"])
            self.assertEqual(Response.objects.filter(survey=s["id"]).count(), 1)
            self.end(s)
            self.reply("zikfet", s, q0=1, status=400)
            self.assertEqual(self.listed("zikfet"), set())

    def test_answers_are_checked(self, _):
        s = self.make("pg")
        for bad in ({"q1": [1]}, {"q0": 3}, {"q0": True}, {"q0": 1, "q1": [9]}, {"q0": 1, "q3": 6}, {"q0": 1, "q4": [7]},
                    {"q0": 1, "q5": "demain"}, {"q0": 1, "q5": "2027-01-01T25:00"}, {"q0": 1, "q2": "x" * 2001}):
            self.reply("zikfet", s, status=400, **bad)
        self.reply("zikfet", s, q0=1, q1=[], q2="  ", q3=5, q4=[], q5="2004-02-29")
        kept = Response.objects.get().answers
        self.assertEqual([kept.get(str(q["id"])) for q in s["questions"]], [1, None, None, 5, [], "2004-02-29"])

    def test_form_is_checked(self, _):
        one = {"kind": "single", "title": "Q", "options": [{"label": "A"}]}
        for bad in ({"title": " "}, {"questions": []}, {"questions": [one]}, {"audiences": []}, {"audiences": ["rien"]},
                    {"questions": [{**one, "options": [{"label": "A"}, {"label": "a"}]}]}, {"questions": [{"kind": "x", "title": "Q"}]},
                    {"closes_at": timezone.now().isoformat()}, {"closes_at": "2099-01-01T00:00:00Z"}, {"closes_at": "demain"},
                    {"admins": ["inconnu"]}):
            body = {"audiences": ["elec"], **bad}
            self.make("pg", *body.pop("audiences") or [""], status=400, **body)
        self.assertEqual(Survey.objects.count(), 0)
        slots = self.make("pg")["questions"][4]["options"]
        self.assertEqual([o["label"] for o in slots], ["ven. 15 janv. 18:30 à 20:00", "sam. 16 janv. 20:00"])

    def test_questions_locked_once_answered(self, _):
        s = self.make("pg")
        self.send("pg", "patch", f"/{s['id']}", {"questions": QUESTIONS[:2]})
        s = self.send("pg", "get", f"/{s['id']}")
        self.assertEqual(len(s["questions"]), 2)
        self.reply("zikfet", s, q0=1)
        for change in ({"questions": QUESTIONS}, {"anonymous": True}, {"audiences": ["tous"]}):
            self.send("pg", "patch", f"/{s['id']}", change, status=400)
        self.assertEqual(self.send("pg", "patch", f"/{s['id']}", {"title": "Pizzas"})["title"], "Pizzas")
        self.send("zikfet", "patch", f"/{s['id']}", {"title": "x"}, status=403)
        self.end(s)
        later = (timezone.now() + timedelta(days=1)).isoformat()
        self.send("pg", "patch", f"/{s['id']}", {"closes_at": later}, status=400)  # terminé pour de bon

    # --- Résultats ---

    def test_results_only_for_survey_admins(self, _):
        s = self.make("pg", "tous", admins=["zikfet"])
        self.review("comm", s, "accept")
        self.reply("rezal", s, q0=1)
        for user in ("rezal", "admin", "comm"):  # ni un PG, ni un admin Kinapp, ni Com int
            for url in ("resultats", "export"):
                self.send(user, "get", f"/{s['id']}/{url}", status=403)
            self.send(user, "post", f"/{s['id']}/clore", status=403)
        for user in ("pg", "zikfet"):
            self.assertEqual(self.send(user, "get", f"/{s['id']}/resultats")["responses"], 1)
        self.assertEqual(self.send("rezal", "get", f"/{s['id']}")["admins"][0]["username"], "zikfet")
        self.assertEqual(self.send("zikfet", "post", f"/{s['id']}/clore")["state"], "closed")
        self.reply("comm", s, q0=1, status=400)

    def test_results_and_csv_by_name(self, _):
        s = self.make("pg")
        self.reply("pg", s, q0=1, q1=[1, 2], q2="=1+1", q3=4, q4=[1], q5="2004-02-29T08:00")
        self.reply("zikfet", s, q0=1, q3=5, q4=[])
        res = self.send("pg", "get", f"/{s['id']}/resultats")
        q = res["questions"]
        self.assertEqual(q[0]["bars"], [{"label": "Oui", "count": 2, "who": ["Zgeg 42", "Zi'Kfet"]}, {"label": "Non", "count": 0, "who": []}])
        self.assertEqual([b["count"] for b in q[1]["bars"]], [1, 1, 0])
        self.assertEqual((q[1]["answered"], q[2]["texts"], q[3]["mean"]), (1, [{"text": "=1+1", "who": "Zgeg 42"}], 4.5))
        self.assertEqual(q[4]["bars"][-1], {"label": "Aucun créneau", "count": 1, "who": ["Zi'Kfet"]})
        self.assertEqual(q[5]["bars"][0]["label"], "dim. 29 févr. 08:00")
        r = self.send("pg", "get", f"/{s['id']}/export")
        self.assertIn('filename="pizza-', r["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(b"".join(r.streaming_content).decode("utf-8-sig")), delimiter=";"))
        self.assertEqual((rows[0][0], rows[0][4]), ("PG", "Pizza ?"))
        self.assertEqual((rows[1][0], rows[1][4:]), ("Zgeg 42", ["Oui", "Chorizo, Miel", "'=1+1", "4", "ven. 15 janv. 18:30 à 20:00", "29/02/2004 08:00"]))
        self.assertEqual(rows[2][8], "Aucun créneau")

    def test_anonymous_names_nobody(self, _):
        s = self.make("pg", anonymous=True)
        self.reply("zikfet", s, q0=1, q2="secret")
        r = Response.objects.get()
        self.assertEqual((len(r.who), r.at), (64, None))
        res = self.send("pg", "get", f"/{s['id']}/resultats")
        self.assertEqual((res["who"], res["questions"][0]["bars"][0]["who"], res["questions"][2]["texts"]),
                         ([], [], [{"text": "secret", "who": ""}]))
        text = b"".join(self.send("pg", "get", f"/{s['id']}/export").streaming_content).decode()
        self.assertTrue(text.startswith("\ufeffPizza ?;"))
        self.assertNotIn("zikfet", text.lower())
        # À la clôture, l'empreinte disparaît : même le serveur ne retrouve plus la réponse.
        before = r.who
        self.end(s)
        self.assertFalse(self.send("pg", "get", f"/{s['id']}")["answered"])
        survey = Survey.objects.get()
        self.assertEqual((survey.sealed, survey.secret), (True, ""))
        self.assertNotEqual(Response.objects.get().who, before)
        self.assertEqual(self.send("pg", "get", f"/{s['id']}/resultats")["responses"], 1)

    def test_profile_removal_and_purge(self, _):
        for anonymous in (False, True):
            s = self.make("pg", anonymous=anonymous)
            self.reply("zikfet", s, q0=1)
        delete_kinapp_user(self.users["zikfet"])
        self.assertEqual(Response.objects.count(), 0)
        with override_settings(KINAPP_SURVEY_DAYS=30):
            Survey.objects.filter(pk=s["id"]).update(closes_at=timezone.now() - timedelta(days=31))
            self.assertEqual(rules.purge(), 1)
        self.assertEqual(Survey.objects.count(), 1)

    def test_removal(self, _):
        s = self.make("pg", "elec")
        self.send("zikfet", "delete", f"/{s['id']}", status=403)
        self.send("pg", "delete", f"/{s['id']}", status=204)
        s = self.make("admin", "tous")
        self.send("pg", "delete", f"/{s['id']}", status=403)
        self.send("comm", "delete", f"/{s['id']}", status=204)
        self.assertIn("Pizza", ActionLog.objects.first().text)

    def test_deleted_channel_does_not_open_the_survey(self, _):
        s = self.make("pg", "elec")
        self.elec.delete()
        self.send("rezal", "get", f"/{s['id']}", status=404)

    # --- Notifications : Com int d'abord ---

    def pushes(self, fn):
        """Notifications parties pendant `fn` : [(titre, {destinataires})]."""
        PushSubscription.objects.all().delete()
        for name, user in self.users.items():
            PushSubscription.objects.create(user=user, endpoint=f"https://fcm.googleapis.com/{name}", **browser_keys())
        out = []
        with override_settings(PUSH=PUSH_ON), mock.patch(
            "notifs.push.send", side_effect=lambda subs, data: out.append((data["title"], {s.user.username for s in subs}))
        ), self.captureOnCommitCallbacks(execute=True):
            result = fn()
        return result, out

    def test_nothing_sent_unless_asked(self, _):
        for user, target in (("pg", "elec"), ("comm", "tous"), ("admin", "tous")):
            self.assertEqual(self.pushes(lambda: self.make(user, target))[1], [])

    def test_boquette_survey_online_but_push_waits_for_com_int(self, _):
        s, sent = self.pushes(lambda: self.make("pg", "elec", notify=True))
        self.assertEqual((s["state"], s["notify"]), ("published", "asked"))
        self.assertEqual(sent, [("📝 Sondage à valider : [Pizza]", {"comm"})])
        self.review("admin", s, "accept", status=404)  # un admin n'est pas Com int
        self.assertEqual(self.send("comm", "get", f"/{s['id']}")["to_decide"], ["notification"])
        _, sent = self.pushes(lambda: self.review("comm", s, "accept"))
        self.assertEqual(sent, [("📊 [Pizza]", {"zikfet"}), ("✅ [Pizza]", {"pg"})])
        _, sent = self.pushes(lambda: self.send("pg", "patch", f"/{s['id']}", {"title": "Pizzas", "notify": True}))
        self.assertEqual(sent, [])  # une seule fois

    def test_admin_push_waits_too_but_not_com_int(self, _):
        s, sent = self.pushes(lambda: self.make("admin", "tous", notify=True))
        self.assertEqual((s["state"], s["notify"], sent[0][1]), ("published", "asked", {"comm"}))
        self.review("rezal", s, "accept", status=400)
        s, sent = self.pushes(lambda: self.make("comm", "tous", notify=True))
        self.assertEqual(sent, [("📊 [Pizza]", {"pg", "admin", "zikfet", "rezal"})])

    def test_push_refused_keeps_survey_online(self, _):
        s = self.make("pg", "elec", notify=True)
        _, sent = self.pushes(lambda: self.review("comm", s, "refuse", note="trop"))
        self.assertEqual(sent, [("❌ [Pizza]", {"pg"})])
        seen = self.send("pg", "get", f"/{s['id']}")
        self.assertEqual((seen["state"], seen["notify"]), ("published", "refused"))
        self.send("pg", "patch", f"/{s['id']}", {"title": "Pizza 2"})
        self.assertEqual(Survey.objects.get().notify, "refused")

    def test_target_zident_cannot_release_the_push(self, _):
        s = self.make("pg", "cercle", notify=True)
        _, sent = self.pushes(lambda: self.review("rezal", s, "accept"))
        self.assertEqual(sent, [("✅ [Pizza]", {"pg"})])
        _, sent = self.pushes(lambda: self.review("comm", s, "accept"))
        self.assertEqual(sent[0], ("📊 [Pizza]", {"rezal"}))

    def test_accept_without_push(self, _):
        s = self.make("pg", "tous", notify=True)
        _, sent = self.pushes(lambda: self.review("comm", s, "silent"))
        self.assertEqual(sent, [("✅ [Pizza]", {"pg"})])
        self.assertIn("Pizza", self.listed("zikfet"))

    def test_edit_after_agreement_asks_again(self, _):
        """Accord donné, pas encore envoyé (le Zident visé doit accepter) : un changement le retire."""
        s = self.make("pg", "cercle", notify=True)
        Survey.objects.update(notify="accepted")
        self.send("pg", "patch", f"/{s['id']}", {"title": "Autre chose"})
        self.assertEqual(Survey.objects.get().notify, "asked")
