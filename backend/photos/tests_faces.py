"""« Mes photos » : liste des autorisés tenue par les admins, photos de référence des PG."""
import io
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from content.models import ActionLog
from content.tests import MOCK_USERS, client_for, sync_user

from . import engine, faces, nas, search, selfies
from .faces import allowed
from .models import Album, FaceAccess, FaceMatch, FaceSelfie, Photo

URL = "/api/administration/reconnaissance"


@mock.patch("content.audiences.ldap_groups", return_value={"phot_ss": {"pg"}})
class FaceAccessTests(TestCase):
    def setUp(self):
        self.admin = client_for("admin")
        self.pg = sync_user(MOCK_USERS["pg"])

    def test_admins_only(self, _):
        FaceAccess.objects.create(user=self.pg)
        for u in ("pg", "comm", "zikfet"):  # pg est phot'ss, et déjà autorisé
            c = client_for(u)
            self.assertEqual(c.get(URL).status_code, 403, u)
            self.assertEqual(c.post(URL, {"username": u}, format="json").status_code, 403, u)
            self.assertEqual(c.delete(f"{URL}/pg").status_code, 403, u)
        self.assertEqual(FaceAccess.objects.count(), 1)

    def test_add_then_remove(self, _):
        self.assertFalse(allowed(self.pg))
        self.assertFalse(allowed(get_user_model().objects.get(username="admin")))  # un admin non plus
        for login in ("pg", "PG"):  # deux fois : une seule ligne, une seule trace
            rows = self.admin.post(URL, {"username": login}, format="json").json()
        self.assertEqual([r["username"] for r in rows], ["pg"])
        self.assertTrue(rows[0]["by"])
        self.assertTrue(allowed(self.pg))
        self.assertEqual(self.admin.delete(f"{URL}/pg").status_code, 204)
        self.assertFalse(allowed(self.pg))
        self.assertEqual(self.admin.delete(f"{URL}/pg").status_code, 404)
        self.assertEqual(ActionLog.objects.filter(text__contains="reconnaissance faciale").count(), 2)

    def test_unknown_person_refused(self, _):
        for login in ("inconnu", "", None):
            self.assertEqual(self.admin.post(URL, {"username": login}, format="json").status_code, 400)

    def test_deleted_with_profile(self, _):
        FaceAccess.objects.create(user=self.pg)
        self.pg.delete()
        self.assertFalse(FaceAccess.objects.exists())


ME = "/api/photos/moi"


def photo(name="moi.jpg", color="red"):
    out = io.BytesIO()
    img = Image.new("RGB", (300, 400), color)
    exif = img.getexif()
    exif[0x010F] = "MarqueDuTelephone"
    img.save(out, "JPEG", exif=exif)
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


@mock.patch("content.audiences.ldap_groups", return_value={})
class MyPhotosTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        conf = override_settings(PHOTOS={**settings.PHOTOS, "CACHE_DIR": self.tmp})
        conf.enable()
        self.addCleanup(conf.disable)
        self.admin, self.me, self.other = client_for("admin"), client_for("pg"), client_for("comm")
        for c in (self.admin, self.me, self.other):
            c.post("/api/me/accept-terms")
        self.pg = get_user_model().objects.get(username="pg")
        self.access = FaceAccess.objects.create(user=self.pg)

    def files(self):
        return [f for f in self.tmp.rglob("*") if f.is_file()]

    def add(self, n=2, client=None, **kw):
        return (client or self.me).post(ME, {"consent": "true", "images": [photo() for _ in range(n)], **kw})

    def test_only_allowed_people(self, _):
        self.assertTrue(self.me.get("/api/photos/albums").json()["faces"])
        self.assertFalse(self.other.get("/api/photos/albums").json()["faces"])
        self.assertEqual(self.other.get(ME).status_code, 403)
        self.assertEqual(self.add(client=self.other).status_code, 403)

    def test_add_needs_consent_and_real_photos(self, _):
        self.assertEqual(self.add(consent="false").status_code, 400)
        self.assertEqual(self.me.post(ME, {"consent": "true"}).status_code, 400)
        bad = SimpleUploadedFile("x.jpg", b"pas une image")
        self.assertEqual(self.me.post(ME, {"consent": "true", "images": [photo(), bad]}).status_code, 400)
        self.assertEqual(self.add(5).status_code, 400)
        self.assertEqual((self.files(), FaceSelfie.objects.count()), ([], 0))
        self.assertEqual(self.add(3).json()["status"], "pending")
        self.assertEqual(self.add(2).status_code, 400)  # 5 en tout

    def test_files_are_encrypted_and_private(self, _):
        row = self.add().json()["photos"][0]
        for f in self.files():
            self.assertNotIn(b"WEBP", f.read_bytes())
        mine = self.me.get(row["url"])
        self.assertEqual(Image.open(io.BytesIO(mine.content)).format, "WEBP")
        self.assertNotIn(b"MarqueDuTelephone", mine.content)
        self.assertEqual(mine["Cache-Control"], "private, no-store")
        FaceAccess.objects.create(user=get_user_model().objects.get(username="comm"))
        self.assertEqual(self.other.get(row["url"]).status_code, 404)  # autorisé, mais pas à lui
        self.assertEqual(self.other.delete(row["url"]).status_code, 404)

    def test_review_by_another_admin(self, _):
        self.add()
        row = self.admin.get(URL).json()[0]
        self.assertEqual((row["status"], len(row["photos"])), ("pending", 2))
        self.assertEqual(self.admin.get(row["photos"][0]).status_code, 200)
        self.assertEqual(self.me.get(row["photos"][0]).status_code, 403)
        self.assertEqual(self.me.post(f"{URL}/pg/validation", {"decision": "accept"}, format="json").status_code, 403)
        self.assertEqual(self.admin.post(f"{URL}/pg/validation", {"decision": "accept"}, format="json").status_code, 204)
        # Validé : l'admin ne voit plus les photos.
        self.assertEqual(self.admin.get(URL).json()[0]["photos"], [])
        self.assertEqual(self.admin.get(row["photos"][0]).status_code, 404)
        # Une photo de plus : à revérifier.
        self.assertEqual(self.add(1).json()["status"], "pending")
        self.admin.post(f"{URL}/pg/validation", {"decision": "refuse"}, format="json")
        self.assertEqual((self.me.get(ME).json()["status"], self.files()), ("refused", []))

    def test_admin_cannot_review_himself(self, _):
        FaceAccess.objects.create(user=get_user_model().objects.get(username="admin"))
        self.add(client=self.admin)
        row = next(r for r in self.admin.get(URL).json() if r["username"] == "admin")
        self.assertEqual((row["own"], row["photos"]), (True, []))
        self.assertEqual(self.admin.post(f"{URL}/admin/validation", {"decision": "accept"}, format="json").status_code, 404)

    def test_everything_is_erased(self, _):
        self.add(2)
        first = self.me.get(ME).json()["photos"][0]
        self.assertEqual(len(self.me.delete(first["url"]).json()["photos"]), 1)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.me.delete(ME).json()["status"], "")
        self.access.refresh_from_db()
        self.assertEqual((self.files(), self.access.consent_at), ([], None))
        self.assertTrue(allowed(self.pg))
        self.add()
        FaceSelfie.objects.update(created_at=timezone.now() - timedelta(days=faces.KEEP_DAYS + 1))
        self.assertEqual((faces.purge(), self.files()), (1, []))
        self.add()
        self.admin.delete(f"{URL}/pg")  # accès retiré par l'admin
        self.assertEqual(self.files(), [])
        FaceAccess.objects.create(user=self.pg)
        self.add()
        self.pg.delete()
        self.assertEqual(self.files(), [])


class FakeNas:
    """Le « contenu » d'une photo est son chemin."""
    down = False

    def login(self):
        if FakeNas.down:
            raise nas.NasError("NAS injoignable (test)")

    def logout(self):
        pass

    def download(self, path):
        self.login()
        if "illisible" in path:
            raise nas.NasError("fichier illisible sur le NAS")
        yield path.encode()


@mock.patch("content.audiences.ldap_groups", return_value={})
class SearchTests(TestCase):
    """De l'inscription au dossier « Mes photos », avec un faux service de calcul."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        conf = override_settings(PHOTOS={**settings.PHOTOS, "CACHE_DIR": self.tmp, "FACES_URL": "http://visages.test"})
        conf.enable()
        self.addCleanup(conf.disable)
        caches["shared"].clear()
        # {(photo, login): (première lecture, deuxième lecture)}, et nombre de visages des autres photos.
        self.scores, self.faces, self.calls = {}, {}, []
        for name, fake in (("reference", self.reference), ("search", self.search), ("healthy", lambda: True)):
            p = mock.patch.object(engine, name, fake)
            p.start()
            self.addCleanup(p.stop)
        self.sent = mock.patch("notifs.push.schedule_my_photos").start()
        self.to_review = mock.patch("notifs.push.schedule_faces_to_review").start()
        self.addCleanup(mock.patch.stopall)
        self.admin = client_for("admin")
        self.soiree = Album.objects.create(path="/p/soiree", title="Soirée", visible=True, date="2026-12-01")
        self.manip = Album.objects.create(path="/p/manip", title="Manip", visible=True, date="2026-11-01")
        self.shots = {n: Photo.objects.create(album=a, path=n, name=n, ready=True)
                      for n, a in (("s1", self.soiree), ("s2", self.soiree), ("s3", self.soiree), ("m1", self.manip))}
        self.me = self.sign_up("pg")
        self.worker = search.Worker(FakeNas())
        FakeNas.down = False

    def reference(self, data, timeout=60):
        return {"faces": 1, "ref": "empreinte"}

    def search(self, data, people):
        name = data.decode()
        self.calls.append((name, sorted(people)))
        out = {}
        for k, p in people.items():
            login = FaceAccess.objects.get(pk=k).user.username
            first, second = self.scores.get((name, login), (0, 0))
            look2 = p.get("seeds") is not None
            out[k] = {"score": second if look2 else first, "face": f"visage {name}" if not look2 and first >= 0.42 else None}
        return {"faces": self.faces.get(name, 3), "scores": out}

    def sign_up(self, login):
        c = client_for(login)
        c.post("/api/me/accept-terms")
        FaceAccess.objects.create(user=get_user_model().objects.get(username=login))
        r = c.post(ME, {"consent": "true", "images": [photo(), photo()]})
        self.assertEqual(r.status_code, 200)
        self.admin.post(f"{URL}/{login}/validation", {"decision": "accept"}, format="json")
        return c

    def tick(self, *albums, on=True):
        r = self.admin.post("/api/administration/visages", {"albums": [a.pk for a in albums], "on": on}, format="json")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def work(self):
        self.calls = []
        while self.worker.step():
            pass
        search.announce()
        return [n for n, _ in self.calls]

    def names(self, client=None):
        return [p["name"] for p in (client or self.me).get(f"{ME}/trouvees").json()["photos"]]

    def files(self):
        return [f for f in self.tmp.rglob("*") if f.is_file()]

    def test_from_sign_up_to_folder(self, _):
        self.scores = {("s1", "pg"): (0.5, 0.5), ("s2", "pg"): (0.3, 0.4), ("s3", "pg"): (0.25, 0.3)}
        self.assertEqual(self.me.get(ME).json()["search"], {"total": 0, "left": 0, "alive": False, "eta": None})
        self.assertEqual(self.work(), [])  # aucun album coché : rien n'est lu
        self.assertFalse(self.sent.called)
        # L'empreinte est prête : les photos de référence sont effacées, le fichier est chiffré.
        self.assertEqual((FaceSelfie.objects.count(), len(self.files())), (0, 1))
        self.assertNotIn(b"empreinte", self.files()[0].read_bytes())
        self.tick(self.soiree)
        s = self.me.get(ME).json()["search"]
        self.assertEqual((s["total"], s["left"], s["alive"]), (3, 3, True))
        self.assertIsNotNone(s["eta"])
        self.assertEqual(self.work(), ["s1", "s2", "s3", "s1", "s2", "s3"])  # deux lectures, jamais l'album Manip
        self.assertEqual(self.names(), ["s1", "s2"])  # s2 gagné, s3 écarté à la deuxième lecture
        self.assertEqual(FaceMatch.objects.count(), 2)
        self.assertEqual(self.me.get(ME).json()["search"]["left"], 0)
        self.assertEqual(self.sent.call_args.args[1:], (2, None))
        self.assertEqual(self.work(), [])  # rien à refaire, pas de deuxième notification
        self.assertEqual(self.sent.call_count, 1)

    def test_only_what_is_new_is_read_again(self, _):
        self.faces = {"s3": 0}
        self.tick(self.soiree)
        self.work()
        Photo.objects.create(album=self.soiree, path="s4", name="s4", ready=True)
        self.assertEqual(self.work(), ["s4"])
        other = self.sign_up("comm")
        pk = str(FaceAccess.objects.get(user__username="comm").pk)
        self.scores = {("s2", "comm"): (0.6, 0.6)}
        self.work()
        # Le nouvel inscrit seul est cherché, et pas dans la photo sans visage.
        self.assertEqual(self.calls, [("s1", [pk]), ("s2", [pk]), ("s4", [pk]), ("s2", [pk])])
        self.assertEqual((self.names(other), self.names()), (["s2"], []))

    def test_cannot_see_more_than_in_albums(self, _):
        self.scores = {(n, "pg"): (0.9, 0.9) for n in self.shots}
        self.tick(self.soiree, self.manip)
        self.work()
        self.assertEqual(self.names(), ["s1", "s2", "s3", "m1"])
        Photo.objects.filter(name="s1").update(hidden=True)
        Album.objects.filter(pk=self.manip.pk).update(proms="999")
        self.assertEqual(self.names(), ["s2", "s3"])
        Album.objects.filter(pk=self.soiree.pk).update(visible=False)
        self.assertEqual(self.names(), [])

    def test_not_me(self, _):
        self.scores = {("s1", "pg"): (0.9, 0.9), ("s2", "pg"): (0.8, 0.8)}
        self.tick(self.soiree)
        self.work()
        access = FaceAccess.objects.get(user__username="pg")
        self.assertEqual(len(selfies.load_face(access)["seeds"]), 2)
        url = f"{ME}/trouvees/{self.shots['s2'].pk}"
        self.assertEqual(self.me.post(url).status_code, 204)
        # Le visage de l'autre personne n'est pas gardé, et la photo ne revient pas.
        self.assertEqual([s[2] for s in selfies.load_face(access)["seeds"]], ["visage s1"])
        Photo.objects.update(faces_at=None)
        self.work()
        self.assertEqual(self.names(), ["s1"])
        self.assertEqual(self.me.delete(url).status_code, 204)
        self.assertEqual(self.names(), ["s1", "s2"])
        self.assertEqual(self.me.post(f"{ME}/trouvees/{self.shots['s3'].pk}").status_code, 404)

    def test_withdrawal_erases_everything(self, _):
        self.scores = {("s1", "pg"): (0.9, 0.9)}
        self.tick(self.soiree)
        self.work()
        access = FaceAccess.objects.get(user__username="pg")
        self.assertEqual(self.me.post(ME, {"consent": "true", "images": [photo()]}).status_code, 400)
        self.me.delete(ME)
        self.assertEqual((self.files(), FaceMatch.objects.count(), self.names()), ([], 0, []))
        # Une lecture déjà partie ne remet rien.
        search._save(access, self.shots["s1"], {"score": 0.9, "face": "x"}, final=False)
        self.assertEqual((self.files(), FaceMatch.objects.count()), ([], 0))
        self.assertEqual(self.work(), [])

    def test_album_unticked_and_admin_only(self, _):
        self.scores = {("s1", "pg"): (0.9, 0.9)}
        self.tick(self.soiree)
        self.work()
        r = self.tick(self.soiree, on=False)
        self.assertEqual([a["on"] for a in r["albums"]], [False, False])
        self.assertEqual((FaceMatch.objects.count(), Photo.objects.filter(faces_at=None).count()), (0, 4))
        self.assertEqual(self.me.get("/api/administration/visages").status_code, 403)
        self.assertEqual(self.me.post("/api/administration/visages", {"albums": [self.manip.pk], "on": True},
                                      format="json").status_code, 403)

    def test_old_consent_must_be_renewed(self, _):
        FaceAccess.objects.update(consent_version="2026-12-essai")
        self.tick(self.soiree)
        self.assertEqual(self.work(), [])
        r = self.me.get(ME).json()
        self.assertEqual((r["outdated"], r["search"]), (True, None))
        self.assertFalse(self.me.post(ME, {"consent": "true"}).json()["outdated"])  # sans revalidation
        self.assertEqual(self.work(), ["s1", "s2", "s3"])

    def test_outage_then_broken_photos(self, _):
        Photo.objects.filter(name="s1").update(path="illisible")
        self.tick(self.soiree)
        self.worker.step()  # empreinte
        FakeNas.down = True
        for _i in range(5):
            with self.assertRaises(nas.NasError):
                self.worker.step()
        self.assertEqual(search.to_read().count(), 3)  # panne générale : aucune photo perdue
        FakeNas.down = False
        self.assertEqual(self.work(), ["s2", "s3"])
        # Une photo qui fait tomber le service à chaque fois est laissée de côté.
        Photo.objects.filter(name="s2").update(faces_at=None)
        with mock.patch.object(engine, "search", side_effect=engine.EngineDown("x")):
            for _i in range(2):
                with self.assertRaises(engine.EngineDown):
                    self.worker.step()
            self.assertTrue(self.worker.step())
        self.assertEqual(search.to_read().count(), 0)

    def test_photo_without_one_face_is_refused(self, _):
        self.me.delete(ME)
        for n, word in ((0, "aucun visage"), (2, "plusieurs visages")):
            with mock.patch.object(engine, "reference", return_value={"faces": n, "ref": None}):
                r = self.me.post(ME, {"consent": "true", "images": [photo(), photo()]})
            self.assertEqual(r.status_code, 400)
            self.assertIn(word, r.json()["detail"])
        self.to_review.reset_mock()
        with mock.patch.object(engine, "reference", side_effect=engine.EngineDown("x")):  # service arrêté : accepté
            self.assertEqual(self.me.post(ME, {"consent": "true", "images": [photo(), photo()]}).status_code, 200)
        self.assertEqual(self.to_review.call_count, 1)
