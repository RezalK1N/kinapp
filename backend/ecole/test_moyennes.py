"""Moyennes : import de l'Excel, vote et calcul. Notes, noms et coefficients inventés."""
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from . import moyennes, scolarite
from .management.commands.coefs_import import read_sheet, save
from .models import CourseUnit, Evaluation, EvaluationLink, EvaluationVote
from .test_scolarite import PortalCase


def grid(*lines):
    """Lignes « A|B|C » -> {n° de ligne: {colonne: texte}}."""
    return {n: {c: t.strip() for c, t in enumerate(line.split("|")) if t.strip()} for n, line in enumerate(lines, 1)}


# Même forme que le vrai fichier : deux UE côte à côte, sous-parties, cellules fusionnées.
GIM = grid(
    "|Notes GIM",
    "|UEF|||UEI||LV",
    "|MATA|MDSA||COPA||LV1",
    "|Matériaux|MdS|TOTAL|Concevoir.|TOTAL|Anglais",
    "Coefficient|3.0|1.0|4|6.0|6|2",
    "Moyennes|15|12||9",
    "|MATA||||COPA",
    "|Test 1|TP (Clio)|TOTAL||Arbre|Arbre|Usinage||TOTAL",
    "Coefficient|0.4|0.6|1|Coefficient|0.5|0.25|0.25||1",
    "Note|11|12|||13",
    "|MDSA",
    "|Vibrations|||Non linéaire||TOTAL",
    "|Test|TP|TOTAL|Test|TOTAL",
    "Coefficient|0.5|0.5|0.6|1|0.4|1",
)
MERGED = ["B2:D2", "E2:F2", "B12:D12", "E12:F12", "G12:G13", "H8:I8"]
GIE = grid("", "|UEF", "|ENGA|LV1", "|Énergétique|Anglais", "Coefficient|3|2", "", "|ENGA", "|Ponce", "Coefficient|1")


class ImportTests(SimpleTestCase):
    def test_sheet(self):
        units = {u["code"]: u for u in read_sheet(GIM, MERGED)}
        self.assertEqual([(u["code"], u["name"], u["group"], u["coef"]) for u in units.values()],
                         [("MATA", "Matériaux", "UEF", 3), ("MDSA", "MdS", "UEF", 1), ("COPA", "Concevoir", "UEI", 6),
                          ("LV1", "Anglais", "LV", 2)])
        evals = {c: [(e["name"], e["coef"]) for e in u["evaluations"]] for c, u in units.items()}
        self.assertEqual(evals["MATA"], [("Test 1", 0.4), ("TP (Clio)", 0.6)])
        self.assertEqual(evals["COPA"], [("Arbre", 0.5), ("Arbre (2)", 0.25), ("Usinage", 0.25)])
        # Le poids de chaque sous-partie est sous son TOTAL.
        self.assertEqual(evals["MDSA"], [("Vibrations · Test", 0.3), ("Vibrations · TP", 0.3), ("Non linéaire · Test", 0.4)])
        self.assertEqual(evals["LV1"], [("Note", 1)])

    def test_other_sheet(self):
        with self.assertRaises(ValueError):
            read_sheet(grid("|Bonjour", "|3"), [])


class AverageTests(PortalCase):
    def setUp(self):
        super().setUp()
        save("GIM", read_sheet(GIM, MERGED))
        save("GIE", read_sheet(GIE, []))
        self.lise.notes = [
            ("12/11/2026", "FITE_S7_MATA_DS1", "Matériaux DS", "10,00", "", "", ""),
            ("13/11/2026", "FITE_S7_MATA_TP1", "Matériaux TP 1", "14", "", "", ""),
            ("14/11/2026", "FITE_S7_MATA_TP2", "Matériaux TP 2", "16", "", "", ""),
            ("15/11/2026", "FITE_S7_LV1_ORAL", "Anglais", "", "Absence excusée", "", ""),
            ("12/05/2026", "FITE_S6_THER_DS1", "Thermo", "3", "", "", ""),
        ]
        self.read(self.client)

    def read(self, client):
        self.assertEqual(self.connect(client).status_code, 200)
        self.assertEqual(client.post("/api/lise/notes").status_code, 200)

    def ev(self, name, code="MATA", sheet="GIM"):
        return Evaluation.objects.get(name=name, unit__code=code, unit__sheet=sheet).pk

    def vote(self, code, evaluation, client=None, sheet="GIM"):
        return (client or self.client).post("/api/lise/moyennes/vote", {"sheet": sheet, "code": code, "evaluation": evaluation},
                                            format="json")

    def s7(self, client=None):
        return (client or self.client).get("/api/lise/moyennes").json()["semesters"][0]

    def mata(self, s):
        return next(u for u in s["ues"] if u["code"] == "MATA")

    def test_own_choice_counts_at_once(self):
        d = self.client.get("/api/lise/moyennes").json()
        self.assertEqual([(s["semester"], s["sheet"]) for s in d["semesters"]], [("S7", "GIM"), ("S6", "")])
        self.assertIsNone(self.mata(d["semesters"][0])["average"])
        self.assertEqual(self.vote("FITE_S7_MATA_DS1", self.ev("Test 1")).status_code, 200)
        self.vote("FITE_S7_MATA_TP1", self.ev("TP (Clio)"))
        s = self.vote("FITE_S7_MATA_TP2", self.ev("TP (Clio)")).json()["semesters"][0]
        mata = self.mata(s)  # deux TP sur la même ligne : 15 ; 0,4 x 10 + 0,6 x 15 = 13
        self.assertEqual((mata["average"], mata["covered"], mata["provisional"]), (13, 100, True))
        self.assertEqual(next(g for g in s["groups"] if g["name"] == "UEF")["average"], 13)

    def test_partial_average_uses_only_given_notes(self):
        self.vote("FITE_S7_MATA_DS1", self.ev("Test 1"))
        self.vote("FITE_S7_LV1_ORAL", self.ev("Note", "LV1"))  # pas de note : ne compte pas zéro
        s = self.s7()
        self.assertEqual((self.mata(s)["average"], self.mata(s)["covered"]), (10, 40))
        self.assertIsNone(next(u for u in s["ues"] if u["code"] == "LV1")["average"])

    def test_two_modules_out_of_three(self):
        """REPA : usinage, fonderie, assemblage au choix par paires, coefficients à plus de 1 en tout."""
        repa = [("Usinage", 0.4012, 12), ("Fonderie", 0.4012, 16), ("Assemblage", 0.3439, 9), ("TP", 0.2548, 10)]
        save("GIM", [{"code": "REPA", "name": "Réaliser", "group": "UEI", "coef": 6,
                      "evaluations": [{"name": n, "coef": c} for n, c, _ in repa]}])
        units = list(CourseUnit.objects.filter(sheet="GIM").prefetch_related("evaluations"))
        for skipped in range(3):
            done = [r for i, r in enumerate(repa) if i != skipped]
            notes = [{"code": n.upper(), "title": n, "date": "2026-12-01", "note": str(v), "value": v} for n, _, v in done]
            links = {("GIM", n.upper()): self.ev(n, "REPA") for n, _, _ in done}
            ue = moyennes._semester("S7", notes, "GIM", units, links, {}, {})["ues"][0]
            expected = sum(c * v for _, c, v in done) / sum(c for _, c, _ in done)
            self.assertEqual((ue["average"], ue["covered"]), (round(expected, 2), 100))

    def test_five_votes_then_everyone(self):
        code, good, bad = "FITE_S7_MATA_DS1", self.ev("Test 1"), self.ev("TP (Clio)")
        for i, choice in enumerate([good, bad, good, None, good]):
            c = self.client if i == 1 else self.login(f"pg{i}")
            if c is not self.client:
                self.read(c)
            self.assertFalse(EvaluationLink.objects.exists())
            r = self.vote(code, choice, c)
            self.assertEqual(r.status_code, 200, r.content)
        link = EvaluationLink.objects.get()
        self.assertEqual((link.note_code, link.evaluation_id, link.score), (code, good, "3 sur 5"))
        self.assertFalse(EvaluationVote.objects.exists())
        note = next(n for n in self.s7()["notes"] if n["key"] == code)  # celui qui avait voté autre chose
        self.assertEqual((note["evaluation"], note["settled"]), (good, True))
        self.assertFalse(self.mata(self.s7())["provisional"])
        self.assertEqual(self.vote(code, bad).status_code, 409)

    def test_tie_waits_for_one_more(self):
        conf = override_settings(LISE_PORTAL={**settings.LISE_PORTAL, "VOTES": 2})
        conf.enable()
        self.addCleanup(conf.disable)
        code, a, b = "FITE_S7_MATA_DS1", self.ev("Test 1"), self.ev("TP (Clio)")
        others = [self.login("pg1"), self.login("pg2")]
        for c in others:
            self.read(c)
        self.vote(code, a)
        self.vote(code, b, others[0])
        self.assertFalse(EvaluationLink.objects.exists())
        note = next(n for n in self.s7(others[1])["notes"] if n["key"] == code)
        self.assertEqual((note["votes"], note["voted"], note["evaluation"]), (2, False, None))  # sans dire qui ni quoi
        self.vote(code, b, others[1])
        self.assertEqual(EvaluationLink.objects.get().evaluation_id, b)

    def test_changing_a_vote_is_still_one_vote(self):
        for name in ("Test 1", "TP (Clio)") * 3:
            self.vote("FITE_S7_MATA_DS1", self.ev(name))
        self.assertEqual(EvaluationVote.objects.get().evaluation_id, self.ev("TP (Clio)"))
        self.assertFalse(EvaluationLink.objects.exists())

    def test_refused_votes(self):
        self.assertEqual(self.vote("FITE_S7_AUTRE_DS1", self.ev("Test 1")).status_code, 400)
        self.assertEqual(self.vote("FITE_S7_MATA_DS1", self.ev("Ponce", "ENGA", "GIE")).status_code, 400)
        self.assertEqual(self.vote("FITE_S7_MATA_DS1", "x").status_code, 400)
        self.assertEqual(self.vote("FITE_S7_MATA_DS1", None, sheet="ZZ").status_code, 400)
        stranger = self.login("inconnu")
        self.assertEqual(self.vote("FITE_S7_MATA_DS1", self.ev("Test 1"), stranger).status_code, 401)
        self.assertFalse(EvaluationVote.objects.exists())

    def test_sheet_can_be_chosen(self):
        d = self.client.get("/api/lise/moyennes?S7=GIE&S6=NIMP").json()["semesters"]
        self.assertEqual([s["sheet"] for s in d], ["GIE", ""])

    def test_reimport_keeps_votes(self):
        self.vote("FITE_S7_MATA_DS1", self.ev("Test 1"))
        units = read_sheet(GIM, MERGED)
        units[0]["evaluations"] = [{"name": "Test 1", "coef": 0.7}]
        save("GIM", units[:1])
        self.assertEqual(EvaluationVote.objects.get().evaluation.coef, 0.7)
        self.assertEqual(CourseUnit.objects.filter(sheet="GIM").count(), 1)
        self.assertEqual(CourseUnit.objects.filter(sheet="GIE").count(), 2)

    def test_reading_never_calls_lise(self):
        with mock.patch.object(scolarite.Client, "_send", side_effect=AssertionError):
            self.assertEqual(self.client.get("/api/lise/moyennes").status_code, 200)
