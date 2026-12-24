"""Tags, recherche, PDF joints, pages des boquettes, nom saisi dans le profil (2026-12-24)."""
import io
import os
import shutil
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from accounts.models import Profile

from .models import ActionLog, AssociationPage, Audience, Bool, News, NewsDocument, Tag
from .tests import MOCK_USERS, client_for, sync_user

# pg est Zident de l'Elec ; zikfet en est membre, « ancien » aussi mais il n'est plus dans l'annuaire.
GROUPS = {"team_elec": {"pg", "zikfet", "ancien"}}
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"


def pdf(name="menu.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


def photo():
    out = io.BytesIO()
    Image.new("RGB", (900, 600), "#336699").save(out, "PNG")
    return SimpleUploadedFile("logo.png", out.getvalue(), content_type="image/png")


class MediaCase(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        o = override_settings(MEDIA_ROOT=self.dir)
        o.enable()
        self.addCleanup(o.disable)
        self.elec = Audience.objects.create(key="elec", label="Élec", kind="group", value="team_elec",
                                            publisher_users="pg", order=40)

    def files(self):
        return sorted(f for _, _, fs in os.walk(self.dir) for f in fs)


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class TagTests(MediaCase):
    def test_tags_filter_and_search(self, _):
        comm = client_for("comm")
        r = comm.post("/api/news", {"title": "Soirée crêpes", "audiences": ["tous"], "tags": ["repas", "asso-elec"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([t["label"] for t in r.json()["tags"]], ["Repas", "Élec"])
        comm.post("/api/news", {"title": "Match", "body": "au gymnase", "audiences": ["tous"], "tags": ["sport"]}, format="json")

        def titles(query):
            return [n["title"] for n in client_for("admin").get(f"/api/news?{query}").json()]

        self.assertEqual(titles("tag=repas"), ["Soirée crêpes"])
        self.assertEqual(titles("tag=repas,sport"), ["Match", "Soirée crêpes"])
        self.assertEqual(titles("q=crepes"), ["Soirée crêpes"])  # sans accent
        self.assertEqual(titles("q=ELEC"), ["Soirée crêpes"])  # par son tag
        self.assertEqual(titles("q=gymnase match"), ["Match"])
        self.assertEqual(titles("q=gymnase&tag=repas"), [])

    def test_association_tag_by_default_and_unknown_refused(self, _):
        pg = client_for("pg")
        r = pg.post("/api/news", {"title": "Permanence", "audiences": ["elec"]}, format="json")
        self.assertEqual([t["key"] for t in r.json()["tags"]], ["asso-elec"])
        r = pg.post("/api/news", {"title": "x", "audiences": ["elec"], "tags": ["nimporte"]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = pg.post("/api/events", {"title": "Perm", "start": "2030-01-10T20:00", "audiences": ["elec"], "tags": ["soiree"]}, format="json")
        self.assertEqual([t["key"] for t in r.json()["tags"]], ["soiree"])
        self.assertEqual(len(pg.get("/api/events?tag=soiree&from=2030-01-01").json()), 1)

    def test_search_never_shows_hidden_infos(self, _):
        client_for("pg").post("/api/news", {"title": "Secret elec", "audiences": ["elec"]}, format="json")
        self.assertEqual(client_for("comm").get("/api/news?q=secret").json(), [])
        self.assertEqual(client_for("comm").get("/api/news?tag=asso-elec").json(), [])
        self.assertEqual(len(client_for("zikfet").get("/api/news?q=secret").json()), 1)

    def test_only_channel_managers_edit_topics(self, _):
        self.assertEqual(client_for("pg").post("/api/administration/tags", {"label": "Vélo"}, format="json").status_code, 403)
        admin = client_for("admin")
        r = admin.post("/api/administration/tags", {"label": " Vélo "}, format="json")
        self.assertEqual((r.status_code, r.json()["key"]), (201, "velo"))
        self.assertEqual(admin.post("/api/administration/tags", {"label": "velo"}, format="json").status_code, 400)
        self.assertEqual(admin.patch("/api/administration/tags/velo", {"label": "Vélos"}, format="json").json()["label"], "Vélos")
        self.assertIn("Vélos", [t["label"] for t in client_for("pg").get("/api/tags").json()["topics"]])
        self.assertEqual(admin.delete("/api/administration/tags/velo").status_code, 204)
        self.assertFalse(Tag.objects.filter(key="velo").exists())


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class DocumentTests(MediaCase):
    def test_pdf_read_only_by_who_sees_the_info(self, _):
        pg = client_for("pg")
        r = pg.post("/api/news", {"title": "CR", "audiences": ["elec"], "documents": [pdf("../Compte rendu.PDF")]}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        doc = r.json()["documents"][0]
        self.assertEqual((doc["name"], doc["size"]), ("Compte rendu.pdf", len(PDF)))
        got = client_for("zikfet").get(doc["url"])
        self.assertEqual((got.status_code, b"".join(got.streaming_content)), (200, PDF))
        self.assertEqual((got["Content-Type"], got["X-Content-Type-Options"]), ("application/pdf", "nosniff"))
        self.assertTrue(got["Content-Disposition"].startswith("inline"))
        self.assertTrue(client_for("zikfet").get(doc["url"] + "?dl=1")["Content-Disposition"].startswith("attachment"))
        self.assertEqual(client_for("comm").get(doc["url"]).status_code, 404)
        self.assertNotIn("Compte", self.files()[0])  # nom aléatoire sur le disque
        nid = r.json()["id"]
        r = pg.patch(f"/api/news/{nid}", {"remove_documents": [doc["id"]], "documents": [pdf("b.pdf")]}, format="multipart")
        self.assertEqual([d["name"] for d in r.json()["documents"]], ["b.pdf"])
        self.assertEqual(len(self.files()), 1)
        pg.delete(f"/api/news/{nid}")
        self.assertEqual((NewsDocument.objects.count(), self.files()), (0, []))

    def test_only_real_pdf_with_limits(self, _):
        pg = client_for("pg")

        def send(*files):
            return pg.post("/api/news", {"title": "x", "audiences": ["elec"], "documents": list(files)}, format="multipart")

        self.assertEqual(send(pdf(data=b"<html><script>alert(1)</script>")).status_code, 400)
        self.assertEqual(send(*[pdf(f"{i}.pdf") for i in range(6)]).status_code, 400)
        self.assertEqual(send(pdf(data=PDF + b"0" * (10 * 1024 * 1024))).status_code, 400)
        self.assertEqual(News.objects.count(), 0)


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class BoquettePageTests(MediaCase):
    def setUp(self):
        super().setUp()
        for name in ("pg", "zikfet", "comm", "admin"):
            sync_user(MOCK_USERS[name])
        from django.conf import settings

        Profile.objects.update(terms_version=settings.KINAPP_LEGAL["TERMS_VERSION"])

    def publish(self, **data):
        return client_for("pg").patch("/api/boquettes/elec", {"tagline": "On répare", "published": True, **data}, format="json")

    def test_page_hidden_until_published(self, _):
        comm = client_for("comm")
        client_for("pg").patch("/api/boquettes/elec", {"tagline": "Brouillon"}, format="json")
        page = comm.get("/api/boquettes/elec").json()
        self.assertEqual((page["published"], page["tagline"], page["members"], page["can_manage"]), (False, "", [], False))
        self.assertEqual(self.publish(about="Ligne 1\nLigne 2").status_code, 200)
        page = comm.get("/api/boquettes/elec").json()
        self.assertEqual((page["tagline"], page["about"]), ("On répare", "Ligne 1\nLigne 2"))
        # Le Zident d'abord ; « ancien », absent de l'annuaire, n'est pas montré.
        self.assertEqual([(m["username"], m["zident"]) for m in page["members"]], [("pg", True), ("zikfet", False)])
        self.assertNotIn("phone", page["members"][0])
        row = next(b for b in comm.get("/api/boquettes").json() if b["key"] == "elec")
        self.assertEqual((row["published"], row["role"], row["can_manage"]), (True, None, False))

    def test_only_zident_or_admin_edits(self, _):
        for who, code in (("comm", 403), ("zikfet", 403), ("admin", 200), ("pg", 200)):
            r = client_for(who).patch("/api/boquettes/elec", {"tagline": who}, format="json")
            self.assertEqual(r.status_code, code, who)
        self.assertEqual(self.publish(tagline="", about="").status_code, 400)  # rien à lire
        self.assertEqual(self.publish(tagline="a" * 121).status_code, 400)
        self.assertIn("la page de Élec", ActionLog.objects.first().text)

    def test_zident_manages_members(self, _):
        self.publish()
        Bool.objects.create(user=sync_user(MOCK_USERS["zikfet"]), name="Trez", boquette="Élec", audience=self.elec, state="accepted")
        pg, comm = client_for("pg"), client_for("comm")
        rows = {m["username"]: m for m in pg.get("/api/boquettes/elec").json()["members"]}
        self.assertEqual((rows["zikfet"]["title"], rows["ancien"]["listed"]), ("Trez", False))
        url = "/api/boquettes/elec/membres/zikfet"
        self.assertEqual(pg.patch(url, {"title": "Soudure"}, format="json").status_code, 200)
        self.assertEqual(comm.get("/api/boquettes/elec").json()["members"][1]["title"], "Soudure")
        pg.patch(url, {"hidden": True}, format="json")
        self.assertEqual([m["username"] for m in comm.get("/api/boquettes/elec").json()["members"]], ["pg"])
        self.assertEqual(pg.patch("/api/boquettes/elec/membres/comm", {"hidden": True}, format="json").status_code, 400)
        self.assertEqual(comm.patch(url, {"hidden": False}, format="json").status_code, 403)

    def test_member_hides_himself(self, _):
        self.publish()
        zikfet = client_for("zikfet")
        self.assertEqual(zikfet.patch("/api/boquettes/elec/membres/zikfet", {"title": "Chef"}, format="json").status_code, 403)
        self.assertTrue(zikfet.patch("/api/boquettes/elec/membres/zikfet", {"hidden": True}, format="json").json()["me_hidden"])
        self.assertEqual([m["username"] for m in client_for("comm").get("/api/boquettes/elec").json()["members"]], ["pg"])

    def test_images_replaced_and_removed(self, _):
        pg = client_for("pg")
        r = pg.patch("/api/boquettes/elec", {"tagline": "x", "logo": photo(), "cover": photo()}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        page = AssociationPage.objects.get()
        self.assertEqual((page.logo.width, page.logo.height), (320, 320))
        self.assertEqual(len(self.files()), 2)
        pg.patch("/api/boquettes/elec", {"logo": photo()}, format="multipart")
        self.assertEqual(len(self.files()), 2)
        r = pg.patch("/api/boquettes/elec", {"remove_logo": True, "remove_cover": True}, format="json")
        self.assertEqual((r.json()["logo"], r.json()["cover"], self.files()), (None, None, []))

    def test_terms_required(self, _):
        Profile.objects.update(terms_version="")
        self.assertEqual(client_for("comm").get("/api/boquettes").status_code, 403)


class NameTests(TestCase):
    def test_own_name_in_directory_and_infos_only_in_kinapp(self):
        c = client_for("comm")
        r = c.patch("/api/me", {"custom_first_name": "Cam", "custom_last_name": "Martín"}, format="json")
        self.assertEqual((r.json()["first_name"], r.json()["last_name"], r.json()["niki_first_name"]), ("Cam", "Martín", "Camille"))
        user = sync_user(MOCK_USERS["comm"])
        self.assertEqual(user.first_name, "Camille")  # le nom de niki n'est pas touché
        from accounts import directory

        e = next(e for e in directory.entries() if e["username"] == "comm")
        self.assertEqual((e["first_name"], e["last_name"]), ("Cam", "Martín"))
        c.post("/api/news", {"title": "x", "audiences": ["tous"]}, format="json")
        self.assertEqual(c.get("/api/news").json()[0]["author"]["line"], "Kom' Martín 87")
        self.assertEqual(c.patch("/api/me", {"custom_last_name": "a" * 47}, format="json").status_code, 400)
        self.assertEqual(c.patch("/api/me", {"custom_last_name": ""}, format="json").json()["last_name"], "Martin")
