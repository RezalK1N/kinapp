"""Bool'ss (demande, suggestions, validation), j'aime et photo de profil (2026-12-24)."""
import io
import os
import shutil
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from accounts.models import Profile

from .models import ActionLog, Audience, Bool, News, NewsLike, Status
from .tests import MOCK_USERS, client_for, sync_user

# pg est Zident de l'Elec ; zikfet en est membre ; comm n'a rien à voir.
GROUPS = {"team_elec": {"pg", "zikfet"}}


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class BoolssTests(TestCase):
    def setUp(self):
        self.elec = Audience.objects.create(key="elec", label="Élec", kind="group", value="team_elec",
                                            publisher_users="pg", order=40)

    def ask(self, who, name="Trez", boquette="elec"):
        return client_for(who).post("/api/boolss", {"name": name, "boquette": boquette}, format="json")

    def test_ask_then_admin_accepts(self, _):
        r = self.ask("zikfet", " Trez  ", "ELEC")
        self.assertEqual(r.status_code, 201, r.content)
        mine = r.json()[0]
        # Boquette reconnue malgré la casse et l'accent : libellé et canal de l'association.
        self.assertEqual((mine["name"], mine["boquette"], mine["state"]), ("Trez", "Élec", "pending"))
        self.assertEqual(Bool.objects.get().audience, self.elec)
        self.assertEqual(self.ask("zikfet", "trez", "Elec").status_code, 400)  # déjà demandé
        admin = client_for("admin")
        self.assertEqual(admin.get("/api/me").json()["boolss_to_review"], 1)
        r = admin.post(f"/api/administration/boolss/{mine['id']}", {"decision": "accept", "color": "#123456"}, format="json")
        self.assertEqual((r.status_code, r.json()["state"], r.json()["color"]), (200, "accepted", "#123456"))
        self.elec.refresh_from_db()
        self.assertEqual(self.elec.color, "#123456")  # la couleur vaut pour toute la boquette
        me = client_for("zikfet").get("/api/me").json()
        self.assertEqual(me["boolss"][0]["state"], "accepted")
        self.assertIn("a accepté le bool'ss", ActionLog.objects.first().text)

    def test_boolss_gives_no_right(self, _):
        before = client_for("comm").get("/api/me").json()["channel_rights"]
        self.ask("comm", "Président", "Elec")
        Bool.objects.update(state="accepted")
        self.assertEqual(client_for("comm").get("/api/me").json()["channel_rights"], before)

    def test_zident_only_for_his_association_and_not_his_own(self, _):
        self.ask("zikfet")
        self.ask("comm", "Zi'Kfet", "Boquette inconnue")
        self.ask("pg", "Chef")
        zident = client_for("pg")
        data = zident.get("/api/administration/boolss").json()
        self.assertEqual([b["username"] for b in data["pending"]], ["zikfet"])
        self.assertFalse(data["can_color"])
        for b in Bool.objects.exclude(user__username="zikfet"):
            self.assertEqual(zident.post(f"/api/administration/boolss/{b.pk}", {"decision": "accept"}, format="json").status_code, 404)
        b = Bool.objects.get(user__username="zikfet")
        url = f"/api/administration/boolss/{b.pk}"
        self.assertEqual(zident.post(url, {"color": "#123456"}, format="json").status_code, 403)
        self.assertEqual(zident.post(url, {"decision": "refuse", "note": "Pas toi"}, format="json").status_code, 200)
        self.assertEqual(client_for("zikfet").get("/api/boolss").json()[0]["review_note"], "Pas toi")
        # Refusé : on peut redemander, l'ancienne demande est remplacée.
        self.assertEqual(self.ask("zikfet").status_code, 201)
        self.assertEqual(Bool.objects.filter(user__username="zikfet").count(), 1)
        for who in ("zikfet", "comm"):
            self.assertEqual(client_for(who).get("/api/administration/boolss").status_code, 403)

    def test_suggestions(self, _):
        self.ask("comm", "Chef", "Club échecs")
        names = client_for("comm").get("/api/boolss/boquettes").json()
        self.assertIn("Élec", names)
        self.assertIn("Com Int", names)
        self.assertNotIn("Club échecs", names)  # pas proposé avant validation
        self.assertFalse(any(n.startswith("Prom's") for n in names))
        Bool.objects.update(state="accepted")
        self.assertIn("Club échecs", client_for("comm").get("/api/boolss/boquettes").json())

    def test_bad_input_and_limit(self, _):
        for name, boquette in (("", "Elec"), ("Trez", " "), ("x" * 47, "Elec"), ("a\u202eb", "Elec")):
            self.assertEqual(self.ask("pg", name, boquette).status_code, 400)
        for i in range(10):
            self.assertEqual(self.ask("pg", f"Rôle {i}").status_code, 201)
        self.assertEqual(self.ask("pg", "De trop").status_code, 400)

    def test_remove_only_mine(self, _):
        self.ask("zikfet")
        pk = Bool.objects.get().pk
        self.assertEqual(client_for("comm").delete(f"/api/boolss/{pk}").status_code, 404)
        self.assertEqual(client_for("zikfet").delete(f"/api/boolss/{pk}").json(), [])

    def test_certification_on_news(self, _):
        self.ask("comm", "Resp", "Com Int")
        self.ask("zikfet")
        mine, other = Bool.objects.get(user__username="comm"), Bool.objects.get(user__username="zikfet")
        c = client_for("comm")

        def post(b):
            return c.post("/api/news", {"title": "Info", "boolss": b}, format="multipart")

        self.assertEqual(post(mine.pk).status_code, 400)  # pas encore validé
        Bool.objects.update(state="accepted")
        self.assertEqual(post(other.pk).status_code, 400)  # pas à lui
        r = post(mine.pk)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["boolss"], {"id": mine.pk, "name": "Resp", "boquette": "Com Int", "color": "#ffcc33"})
        url = f"/api/news/{r.json()['id']}"
        self.assertIsNone(c.patch(url, {"boolss": ""}, format="multipart").json()["boolss"])
        c.patch(url, {"boolss": mine.pk}, format="json")
        mine.state = "refused"
        mine.save()
        self.assertIsNone(c.get(url).json()["boolss"])  # retiré par un admin : plus affiché

    def test_channel_color(self, _):
        admin = client_for("admin")
        self.assertEqual(admin.patch("/api/administration/canaux/elec", {"color": "bleu"}, format="json").status_code, 400)
        self.assertEqual(admin.patch("/api/administration/canaux/elec", {"color": "#00ff00"}, format="json").json()["color"], "#00ff00")


class LikeTests(TestCase):
    def test_like_unlike(self):
        info = News.objects.create(title="Soirée")
        c = client_for("pg")
        url = f"/api/news/{info.pk}/like"
        self.assertEqual(c.post(url).json(), {"likes": 1, "liked": True})
        self.assertEqual(c.post(url).json(), {"likes": 1, "liked": True})  # une fois par PG
        client_for("comm").post(url)
        row = c.get("/api/news").json()[0]
        self.assertEqual((row["likes"], row["liked"]), (2, True))
        self.assertFalse(client_for("zikfet").get("/api/news").json()[0]["liked"])
        self.assertEqual(c.delete(url).json(), {"likes": 1, "liked": False})

    def test_only_visible_published(self):
        author = sync_user(MOCK_USERS["comm"])
        mine = News.objects.create(title="À moi", author=author, only_author=True)
        waiting = News.objects.create(title="Proposée", author=author, status=Status.PENDING)
        self.assertEqual(client_for("pg").post(f"/api/news/{mine.pk}/like").status_code, 404)
        self.assertEqual(client_for("comm").post(f"/api/news/{waiting.pk}/like").status_code, 400)
        self.assertEqual(NewsLike.objects.count(), 0)


class AvatarTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def files(self):
        return [f for _, _, names in os.walk(self.media) for f in names]

    def photo(self, size=(900, 600)):
        out = io.BytesIO()
        Image.new("RGB", size, "red").save(out, "JPEG")
        return SimpleUploadedFile("moi.jpg", out.getvalue(), "image/jpeg")

    def test_square_replace_and_delete(self):
        c = client_for("pg")
        r = c.post("/api/me/avatar", {"photo": self.photo()}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        first = r.json()["avatar"]
        with Image.open(Profile.objects.get(user__username="pg").avatar.path) as im:
            self.assertEqual((im.format, im.size), ("WEBP", (256, 256)))
        r = c.post("/api/me/avatar", {"photo": self.photo((100, 300))}, format="multipart")
        self.assertNotEqual(r.json()["avatar"], first)
        self.assertEqual(len(self.files()), 1)  # l'ancienne photo est effacée
        bad = SimpleUploadedFile("x.jpg", b"<script>", "image/jpeg")
        self.assertEqual(c.post("/api/me/avatar", {"photo": bad}, format="multipart").status_code, 400)
        self.assertEqual(len(self.files()), 1)
        self.assertIsNone(c.delete("/api/me/avatar").json()["avatar"])
        self.assertEqual(self.files(), [])

    def test_removed_with_profile_and_shown_on_news(self):
        c = client_for("comm")
        c.post("/api/me/avatar", {"photo": self.photo()}, format="multipart")
        c.post("/api/news", {"title": "Info"}, format="multipart")
        self.assertIn("/media/avatars/", client_for("pg").get("/api/news").json()[0]["author"]["avatar"])
        self.assertEqual(c.post("/api/me/delete", {"confirm": True}, format="json").status_code, 200)
        self.assertEqual(self.files(), [])
