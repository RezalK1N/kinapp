from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from .models import FamsMember
from .parse import parse_fams, phone
from .sheet import _merge_duplicates, Row
from .tree import Node, build


class ParseTests(TestCase):
    def check(self, raw, main, micro=()):
        f = parse_fams(raw)
        self.assertEqual((f.main, f.micro, f.unknown), (list(main), list(micro), []), raw)

    def test_formes_du_tableau(self):
        self.check("XLVI-77", ["46", "77"])
        self.check("46-77{XLVI-77}", ["46", "77"])
        self.check("134µ109-XVLI-77", ["134"], ["109", "46", "77"])
        self.check("127{127µ20µ131ch}", ["127"], ["20", "131"])
        self.check("36 (36-180µ23)", ["36", "180"], ["23"])
        self.check("110-126u3u94u80", ["110", "126"], ["3", "94", "80"])
        self.check("14mic82", ["14"], ["82"])
        self.check("109-168_134", ["109", "168"], ["134"])
        self.check("24-154 m84", ["24", "154"], ["84"])
        self.check("31³³", ["31"], ["33"])
        self.check("184₁₄₁", ["184"], ["141"])
        self.check("118-163µ72µ²40", ["118", "163"], ["72", "40"])
        self.check("36-180 120-183 55-119 23", ["36", "180"], ["120", "183", "55", "119", "23"])
        self.check("71*83", ["71", "83"])
        self.check("68+1", ["69"])
        self.check("7+62+53 (122)", ["122"])
        self.check("181µ185+123-125", ["181"], ["185", "123", "125"])
        self.check("16+ -59", ["16p", "59"])  # 16+ et 16 : deux fam's (Rézal)
        self.check("16", ["16"])
        self.check("86 CL*", ["86"])
        self.check("81CL*", ["81"])
        self.check("164tt", ["164"])
        self.check("32-47-164BO*", ["32", "47", "164"])
        self.check("116{116µ68+1Me}", ["116"], ["69"])
        self.check("162->", ["162"])
        self.check("162 flèche", ["162"])
        self.check("π145", ["145"])
        self.check("12-92.", ["12", "92"])
        self.check("2/13/2012", ["2", "13"])
        self.check("1.0", ["1"])

    def test_affichage(self):
        from .parse import display_fams

        self.assertEqual(display_fams("7+62+53 (122)"), "122")
        self.assertEqual(display_fams("68+1"), "68+1")
        self.assertEqual(display_fams("1.0"), "1")
        self.assertEqual(display_fams("XLVI-77"), "XLVI-77")

    def test_illisible(self):
        self.assertFalse(parse_fams("").ok)
        self.assertFalse(parse_fams("?? bof").ok)

    def test_telephone(self):
        self.assertEqual(phone("6.12345678E8"), "06 12 34 56 78")
        self.assertEqual(phone("712345678"), "07 12 34 56 78")
        self.assertEqual(phone("+33612345678"), "06 12 34 56 78")
        self.assertEqual(phone("06 12 34 56 78"), "06 12 34 56 78")
        self.assertEqual(phone("12"), "")

    def test_doublon_fusion(self):
        a = Row(224, "179", parse_fams("179"), bucque="Zboub", nom="X")
        b = Row(224, "30-97-179", parse_fams("30-97-179"), bucque="Zboub", nom="X")
        rows = _merge_duplicates([a, b])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].parsed.main, ["179", "30", "97"])


def N(i, proms, main, micro=()):
    return Node(i, proms, frozenset(main), frozenset(micro))


class TreeTests(TestCase):
    def test_fusion_puis_separation(self):
        """L'exemple de Rézal : XLVI et 77 fusionnent en 215. De 226 à 215 une branche,
        de 214 à 210 deux branches."""
        nodes = [N(p, p, ["46", "77"]) for p in range(215, 227)]
        nodes += [N(1000 + p, p, ["46"]) for p in range(210, 215)]
        nodes += [N(2000 + p, p, ["77"]) for p in range(210, 215)]
        nodes += [N(3000 + p, p, ["12"]) for p in range(210, 227)]  # autre fam's
        kept, edges, micros = build(nodes, nodes[10])  # 225
        ids = {n.id for n in kept}
        self.assertEqual(len(kept), 12 + 5 + 5)
        self.assertFalse(any(i >= 3000 for i in ids))
        self.assertIn((215, 1214, False), edges)
        self.assertIn((215, 2214, False), edges)
        self.assertIn((226, 225, False), edges)
        # Depuis un ancien de la 77 : même arbre (la fam's d'aujourd'hui est XLVI-77).
        kept2, _, _ = build(nodes, nodes[12 + 5 + 2])
        self.assertEqual({n.id for n in kept2}, ids)

    def test_micro(self):
        """127µ20 porte la 20 cette année-là, mais pas la lignée 127."""
        nodes = [N(1, 226, ["20"]), N(2, 225, ["127"], ["20"]), N(3, 224, ["20"]), N(4, 224, ["127"]),
                 N(5, 223, ["127"])]
        kept, edges, micros = build(nodes, nodes[0])
        self.assertEqual({n.id for n in kept}, {1, 2, 3})
        self.assertEqual(micros, {2})
        self.assertIn((1, 2, True), edges)
        self.assertIn((2, 3, True), edges)

    def test_annee_manquante(self):
        nodes = [N(1, 216, ["5"]), N(2, 213, ["5"])]  # 214, 215 absents
        kept, edges, _ = build(nodes, nodes[0])
        self.assertEqual(edges, [(1, 2, False)])

    def test_numero_nouveau_qui_microte(self):
        nodes = [N(1, 225, ["189"], ["50", "100"]), N(2, 224, ["50", "100"]), N(3, 226, ["50", "100"])]
        kept, _, micros = build(nodes, nodes[0])
        self.assertEqual({n.id for n in kept}, {1, 2, 3})
        self.assertEqual(micros, set())  # c'est lui qui microte : son arbre est la fam's microtée


class ApiTests(TestCase):
    def setUp(self):
        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        cache.clear()
        self.user = sync_user(MOCK_USERS["pg"])  # fam's 46, prom's 224 dans niki (mock)
        self.c = APIClient()
        self.c.force_authenticate(self.user)
        self.c.post("/api/me/accept-terms")
        mk = FamsMember.objects.create
        self.me = mk(proms=224, fams="XLVI-77", main=["46", "77"], bucque="Zgeg", username="pg", phone="06 00 00 00 01")
        self.old = mk(proms=223, fams="XLVI-77", main=["46", "77"], bucque="Ancien", first_name="A", last_name="B",
                      username="comm", phone="06 00 00 00 02")
        self.other = mk(proms=223, fams="12", main=["12"], bucque="Autre", phone="06 00 00 00 03")

    def test_seulement_sa_fams(self):
        r = self.c.get("/api/fams/arbre", {"fams": "12"})  # paramètre ignoré
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual({n["bucque"] for n in data["nodes"]}, {"Zgeg", "Ancien"})
        self.assertNotIn("06 00 00 00 03", str(data))
        self.assertEqual([n["bucque"] for n in data["nodes"] if n["me"]], ["Zgeg"])
        self.assertEqual(data["edges"], [{"from": self.me.id, "to": self.old.id, "micro": False}])

    def test_fams_du_profil_ignoree(self):
        """Se déclarer d'une autre fam's dans le Profil ne donne pas ses numéros."""
        self.me.delete()
        p = self.user.profile
        p.custom_fams = "12"
        p.save()
        data = self.c.get("/api/fams/arbre").json()
        self.assertNotIn("Autre", str(data))

    def test_masquer_mon_numero(self):
        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        comm = sync_user(MOCK_USERS["comm"])
        comm.profile.hide_phone = True
        comm.profile.save()
        data = self.c.get("/api/fams/arbre").json()
        old = next(n for n in data["nodes"] if n["bucque"] == "Ancien")
        self.assertEqual(old["phone"], "")

    def test_regles_d_usage(self):
        p = self.user.profile
        p.terms_version = ""
        p.save()
        self.assertEqual(self.c.get("/api/fams/arbre").status_code, 403)

    def test_sans_tableau(self):
        FamsMember.objects.all().delete()
        self.assertEqual(self.c.get("/api/fams/arbre").json()["reason"], "not_imported")


class EditTests(ApiTests):
    def test_ajouter_un_archi(self):
        r = self.c.post("/api/fams/membres", {"proms": 221, "fams": "46-77", "bucque": "Vieux"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        m = FamsMember.objects.get(bucque="Vieux")
        self.assertTrue(m.locked)
        self.assertEqual((m.added_by, m.main, m.fams), ("pg", ["46", "77"], "46-77"))
        self.assertIn("Vieux", {n["bucque"] for n in r.json()["tree"]["nodes"]})

    def test_archi_hors_de_l_arbre_refuse(self):
        r = self.c.post("/api/fams/membres", {"proms": 221, "fams": "99", "bucque": "Intrus"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(FamsMember.objects.filter(bucque="Intrus").exists())

    def test_champs_invalides(self):
        for body in ({"proms": 5, "fams": "46", "bucque": "x"}, {"proms": 221, "fams": "??", "bucque": "x"},
                     {"proms": 221, "fams": "46", "bucque": ""}):
            self.assertEqual(self.c.post("/api/fams/membres", body, format="json").status_code, 400, body)

    def test_modifier_sa_fams_seulement(self):
        r = self.c.patch(f"/api/fams/membres/{self.old.id}", {"bucque": "Vénérable"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.old.refresh_from_db()
        self.assertEqual((self.old.bucque, self.old.locked), ("Vénérable", True))
        self.assertEqual(self.c.patch(f"/api/fams/membres/{self.other.id}", {"bucque": "Pirate"}, format="json").status_code, 404)
        self.other.refresh_from_db()
        self.assertEqual(self.other.bucque, "Autre")

    def test_modif_qui_sort_de_l_arbre_annulee(self):
        r = self.c.patch(f"/api/fams/membres/{self.old.id}", {"fams": "99"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.old.refresh_from_db()
        self.assertEqual(self.old.main, ["46", "77"])

    def test_supprimer_seulement_les_ajouts(self):
        self.assertEqual(self.c.delete(f"/api/fams/membres/{self.old.id}").status_code, 400)
        r = self.c.post("/api/fams/membres", {"proms": 221, "fams": "46", "bucque": "Vieux"}, format="json")
        self.assertEqual(self.c.delete(f"/api/fams/membres/{r.json()['id']}").status_code, 200)
        self.assertFalse(FamsMember.objects.filter(bucque="Vieux").exists())
