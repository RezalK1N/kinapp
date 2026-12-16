import io
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.models import Profile
from accounts.providers.base import Identity

from . import images, index, nas
from .models import Album, Folder, Photo, QuotaAlert, RemovalRequest


def jpeg(w=3000, h=2000, gps=True) -> bytes:
    img = Image.new("RGB", (w, h), (200, 30, 30))
    exif = Image.Exif()
    exif[0x0132] = "2025:11:11 10:30:00"
    exif[0x010F] = "Nikon"
    if gps:
        exif[0x8825] = {1: "N", 2: (48.0, 51.0, 0.0)}
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


ROOT = "/drive photss/Prom'ss"
TREE = {
    ROOT: [nas.Entry(f"{ROOT}/GUAI 2025", "GUAI 2025", True), nas.Entry(f"{ROOT}/#recycle", "#recycle", True),
           nas.Entry(f"{ROOT}/lisez-moi.txt", "lisez-moi.txt", False)],
    f"{ROOT}/GUAI 2025": [nas.Entry(f"{ROOT}/GUAI 2025/a.JPG", "a.JPG", False, 100, 1),
                          nas.Entry(f"{ROOT}/GUAI 2025/b.jpg", "b.jpg", False, 100, 1),
                          nas.Entry(f"{ROOT}/GUAI 2025/film.mp4", "film.mp4", False, 100, 1),
                          nas.Entry(f"{ROOT}/GUAI 2025/@eaDir", "@eaDir", True),
                          nas.Entry(f"{ROOT}/GUAI 2025/soir", "soir", True)],
    f"{ROOT}/GUAI 2025/soir": [nas.Entry(f"{ROOT}/GUAI 2025/soir/c.jpeg", "c.jpeg", False, 100, 1)],
}


class FakeNas:
    tree = TREE
    calls: list = []

    def __init__(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def logout(self):
        pass

    http = mock.Mock()

    def list(self, folder):
        FakeNas.calls.append(("list", folder))
        if folder not in self.tree:
            raise nas.NasError("erreur NAS 408")
        yield from self.tree[folder]

    def download(self, path):
        FakeNas.calls.append(("download", path))
        yield jpeg()


class Base(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        photos = {**settings.PHOTOS, "CACHE_DIR": Path(self.tmp), "ROOTS": [ROOT], "NAS_URL": "https://nas.test",
                  "NAS_USER": "u", "NAS_PASSWORD": "p", "MAX_PER_RUN": 0}
        self.override = override_settings(PHOTOS=photos)
        self.override.enable()
        self.patch = mock.patch.object(index, "Client", FakeNas)
        self.patch.start()
        FakeNas.calls = []

    def tearDown(self):
        self.patch.stop()
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)


class IndexTests(Base):
    def test_albums_decouverts_caches_et_pas_traites(self):
        stats = index.run()
        self.assertEqual(stats["albums_new"], 1)  # #recycle et le fichier ignorés
        a = Album.objects.get()
        self.assertEqual((a.title, a.visible), ("GUAI 2025", False))
        self.assertFalse(Photo.objects.exists())
        self.assertFalse([c for c in FakeNas.calls if c[0] == "download"])

    def test_album_publie_photos_et_miniatures(self):
        index.run()
        Album.objects.update(visible=True)
        stats = index.run()
        self.assertEqual(stats["done"], 3)  # a, b, soir/c ; pas la vidéo ni @eaDir
        a = Album.objects.get()
        self.assertEqual(a.photo_count, 3)
        self.assertIsNotNone(a.cover)
        p = Photo.objects.get(name="a.JPG")
        self.assertEqual((p.width, p.height), (1600, 1067))
        self.assertEqual(p.taken_at.year, 2025)
        with Image.open(images.file_path(p.pk, "thumb")) as t:
            self.assertEqual(max(t.size), 400)
            self.assertFalse(t.getexif())  # ni GPS ni appareil
        # Deuxième passe : rien à refaire.
        FakeNas.calls = []
        self.assertEqual(index.run()["done"], 0)
        self.assertFalse([c for c in FakeNas.calls if c[0] == "download"])

    def test_photo_disparue(self):
        index.run()
        Album.objects.update(visible=True)
        index.run()
        tree = {**TREE, f"{ROOT}/GUAI 2025": TREE[f"{ROOT}/GUAI 2025"][1:]}
        with mock.patch.object(FakeNas, "tree", tree):
            index.run()
        p = Photo.objects.get(name="a.JPG")
        self.assertTrue(p.missing)
        self.assertFalse(images.file_path(p.pk, "thumb").exists())
        self.assertEqual(Album.objects.get().photo_count, 2)

    def test_une_seule_passe_a_la_fois(self):
        import fcntl

        with open(Path(self.tmp) / ".index.lock", "w") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertTrue(index.run()["skipped"])
        self.assertFalse(index.run()["skipped"])

    def test_photo_creee_entre_temps(self):
        # Une autre passe a créé la ligne entre la lecture de l'album et la création.
        index.run()
        Album.objects.update(visible=True)
        a = Album.objects.get()
        Photo.objects.create(album=a, path=f"{ROOT}/GUAI 2025/a.JPG", name="a.JPG")
        with mock.patch.object(Album, "photos") as rel:
            rel.all.return_value = []
            rel.exclude.return_value.update.return_value = 0
            todo = index.scan(FakeNas(), a)
        self.assertEqual(len(todo), 3)
        self.assertEqual(Photo.objects.filter(name="a.JPG").count(), 1)

    def test_image_illisible(self):
        index.run()
        Album.objects.update(visible=True)
        with mock.patch.object(FakeNas, "download", lambda self, path: iter([b"pas une image"])):
            stats = index.run()
        self.assertEqual((stats["done"], stats["failed"]), (0, 3))
        self.assertEqual(Album.objects.get().photo_count, 0)


@override_settings(KINAPP_LEGAL={**settings.KINAPP_LEGAL, "TERMS_VERSION": "1"})
class ApiTests(Base):
    def setUp(self):
        super().setUp()
        index.run()
        Album.objects.update(visible=True)
        index.run()
        self.user = sync_user(Identity(username="pg", first_name="P"))
        Profile.objects.update_or_create(user=self.user, defaults={"terms_version": "1"})
        self.c = APIClient()
        self.c.force_authenticate(self.user)

    def test_connexion_et_regles_obligatoires(self):
        self.assertEqual(APIClient().get("/api/photos/albums").status_code, 403)
        Profile.objects.filter(user=self.user).update(terms_version="0")
        self.assertEqual(self.c.get("/api/photos/albums").status_code, 403)

    def test_albums_et_pages(self):
        r = self.c.get("/api/photos/albums").json()
        self.assertEqual([a["title"] for a in r["albums"]], ["GUAI 2025"])
        aid = r["albums"][0]["id"]
        with override_settings(PHOTOS={**settings.PHOTOS, "PAGE_SIZE": 2}):
            r1 = self.c.get(f"/api/photos/albums/{aid}").json()
            r2 = self.c.get(f"/api/photos/albums/{aid}?offset=2").json()
        self.assertEqual((r1["total"], len(r1["photos"]), r1["next"]), (3, 2, 2))
        self.assertEqual((len(r2["photos"]), r2["next"]), (1, None))

    def test_album_non_publie_invisible(self):
        a = Album.objects.get()
        Album.objects.update(visible=False)
        self.assertEqual(self.c.get("/api/photos/albums").json()["albums"], [])
        self.assertEqual(self.c.get(f"/api/photos/albums/{a.pk}").status_code, 404)
        p = Photo.objects.first()
        self.assertEqual(self.c.get(f"/api/photos/{p.pk}/thumb").status_code, 404)

    def test_image_directe_ou_par_caddy(self):
        p = Photo.objects.first()
        r = self.c.get(f"/api/photos/{p.pk}/thumb")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/webp"))
        self.assertEqual(self.c.get(f"/api/photos/{p.pk}/original.jpg").status_code, 404)
        with override_settings(PHOTOS={**settings.PHOTOS, "ACCEL": True}):
            r = self.c.get(f"/api/photos/{p.pk}/large")
        self.assertEqual(r["X-Accel-Redirect"], "/" + images.rel_path(p.pk, "large"))

    def test_demande_de_retrait(self):
        p = Photo.objects.first()
        r = self.c.post(f"/api/photos/{p.pk}/retrait", {"reason": "c'est moi"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Photo.objects.get(pk=p.pk).hidden)
        self.assertEqual(RemovalRequest.objects.get().user, self.user)
        self.assertEqual(self.c.get(f"/api/photos/{p.pk}/thumb").status_code, 404)
        aid = Album.objects.get().pk
        self.assertEqual(self.c.get(f"/api/photos/albums/{aid}").json()["total"], 2)
        # La réindexation ne la remet pas.
        index.run()
        self.assertTrue(Photo.objects.get(pk=p.pk).hidden)

    def test_original_limite(self):
        p = Photo.objects.first()
        with mock.patch.object(nas, "Client", FakeNas), \
                override_settings(PHOTOS={**settings.PHOTOS, "ORIGINALS_PER_DAY": 1}):
            r = self.c.get(f"/api/photos/{p.pk}/original")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(b"".join(r.streaming_content).startswith(b"\xff\xd8"))
            self.assertIn("attachment", r["Content-Disposition"])
            self.assertEqual(self.c.get(f"/api/photos/{p.pk}/original").status_code, 429)

    def test_limite_du_jour_et_alerte(self):
        p = Photo.objects.first()
        with override_settings(PHOTOS={**settings.PHOTOS, "LARGE_PER_DAY": 2}):
            codes = [self.c.get(f"/api/photos/{p.pk}/large").status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 429, 429])
        a = QuotaAlert.objects.get()
        self.assertEqual((a.user, a.kind), (self.user, "large"))
        # Les miniatures ont leur propre compteur.
        self.assertEqual(self.c.get(f"/api/photos/{p.pk}/thumb").status_code, 200)


@override_settings(KINAPP_LEGAL={**settings.KINAPP_LEGAL, "TERMS_VERSION": "1"})
@mock.patch("content.audiences.ldap_groups", return_value={"phot_ss": {"photographe"}, "team_kfet": {"pg"}})
class GestionTests(Base):
    """Les phot'ss gèrent l'onglet : dossiers, publication, prom's, masquage, retraits."""

    def setUp(self):
        super().setUp()
        index.run()
        Album.objects.update(visible=True)
        index.run()
        self.album = Album.objects.get()

        def client(name, proms=""):
            u = sync_user(Identity(username=name, first_name=name))
            Profile.objects.update_or_create(user=u, defaults={"terms_version": "1", "custom_proms": proms})
            u = type(u).objects.get(pk=u.pk)  # profil relu (sync_user l'a mis en cache)
            c = APIClient()
            c.force_authenticate(u)
            return u, c

        self.phot_user, self.phot = client("photographe", "225")
        self.pg_user, self.pg = client("pg", "226")
        _, self.vieux = client("vieux", "224")
        _, self.sans = client("sansproms")

    def test_reserve_aux_phot_ss(self, _g):
        self.assertEqual(self.pg.get("/api/photos/gestion").status_code, 403)
        self.assertEqual(self.pg.patch(f"/api/photos/gestion/albums/{self.album.pk}", {"visible": False},
                                       format="json").status_code, 403)
        self.assertEqual(self.pg.post("/api/photos/gestion/dossiers", {"title": "x"}, format="json").status_code, 403)
        r = self.phot.get("/api/photos/gestion")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([a["title"] for a in r.json()["albums"]], ["GUAI 2025"])
        self.assertTrue(self.phot.get("/api/photos/albums").json()["can_manage"])
        self.assertFalse(self.pg.get("/api/photos/albums").json()["can_manage"])
        # Groupe réglable dans le .env.
        with override_settings(PHOTOS={**settings.PHOTOS, "MANAGER_GROUPS": ["team_kfet"]}):
            self.assertEqual(self.pg.get("/api/photos/gestion").status_code, 200)
            self.assertEqual(self.phot.get("/api/photos/gestion").status_code, 403)

    def test_visible_par_prom_s(self, _g):
        aid = self.album.pk
        p = Photo.objects.filter(album=self.album).first()
        r = self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"proms": ["225", "224"]}, format="json")
        self.assertEqual(r.json()["proms"], ["225", "224"])
        self.assertEqual(Album.objects.get().proms, "225,224")
        # Les 226 ne voient ni l'album, ni ses photos, ni l'original, ni le retrait.
        self.assertEqual(self.pg.get("/api/photos/albums").json()["albums"], [])
        self.assertEqual(self.pg.get(f"/api/photos/albums/{aid}").status_code, 404)
        self.assertEqual(self.pg.get(f"/api/photos/{p.pk}/thumb").status_code, 404)
        self.assertEqual(self.pg.post(f"/api/photos/{p.pk}/retrait", {}, format="json").status_code, 404)
        # Prom's vide : seulement les albums ouverts à tous.
        self.assertEqual(self.sans.get("/api/photos/albums").json()["albums"], [])
        # Les 224 le voient.
        self.assertEqual(len(self.vieux.get("/api/photos/albums").json()["albums"]), 1)
        self.assertEqual(self.vieux.get(f"/api/photos/{p.pk}/thumb").status_code, 200)
        # « Bo225 » et biprom's comptent, comme dans l'annuaire.
        Profile.objects.filter(user=self.pg_user).update(custom_proms="", proms="Bo225")
        self.pg.force_authenticate(type(self.pg_user).objects.get(pk=self.pg_user.pk))
        self.assertEqual(len(self.pg.get("/api/photos/albums").json()["albums"]), 1)
        # Rien de coché = tout le monde.
        self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"proms": []}, format="json")
        self.assertEqual(len(self.sans.get("/api/photos/albums").json()["albums"]), 1)
        # Prom's illisible refusée.
        r = self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"proms": ["22a"]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_dossiers(self, _g):
        aid = self.album.pk
        soirees = self.phot.post("/api/photos/gestion/dossiers", {"title": "Soirées"}, format="json").json()
        p2 = self.phot.post("/api/photos/gestion/dossiers", {"title": "P2", "parent": soirees["id"]},
                            format="json").json()
        vide = self.phot.post("/api/photos/gestion/dossiers", {"title": "Vide"}, format="json").json()
        self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"folder": p2["id"]}, format="json")
        r = self.pg.get("/api/photos/albums").json()
        self.assertEqual(r["albums"][0]["folder"], p2["id"])
        # Le dossier vide n'est pas montré ; les parents comptent les albums de leurs enfants.
        self.assertEqual({(f["title"], f["parent"], f["albums"]) for f in r["folders"]},
                         {("Soirées", None, 1), ("P2", soirees["id"], 1)})
        self.assertNotIn(vide["id"], [f["id"] for f in r["folders"]])
        # Pas de dossier rangé dans lui-même (ou dans son enfant).
        r = self.phot.patch(f"/api/photos/gestion/dossiers/{soirees['id']}", {"parent": p2["id"]}, format="json")
        self.assertEqual(r.status_code, 400)
        # Album caché aux 226 : le dossier aussi.
        self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"proms": ["225"]}, format="json")
        self.assertEqual(self.pg.get("/api/photos/albums").json()["folders"], [])
        # Supprimer un dossier : son contenu remonte d'un cran.
        self.assertEqual(self.phot.delete(f"/api/photos/gestion/dossiers/{p2['id']}").status_code, 204)
        self.assertEqual(Album.objects.get().folder_id, soirees["id"])
        self.assertFalse(Folder.objects.filter(pk=p2["id"]).exists())

    def test_publier_demande_une_actualisation(self, _g):
        aid = self.album.pk
        self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"visible": False}, format="json")
        self.assertEqual(self.pg.get("/api/photos/albums").json()["albums"], [])
        # Le phot'ss voit toujours les photos d'un album non publié (pour le préparer).
        p = Photo.objects.filter(album=self.album).first()
        self.assertEqual(self.phot.get(f"/api/photos/{p.pk}/thumb").status_code, 200)
        self.assertEqual(self.pg.get(f"/api/photos/{p.pk}/thumb").status_code, 404)
        self.assertFalse(index.refresh_requested())
        r = self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"visible": True, "title": "GUAI", "date": "2025-11-11"},
                            format="json").json()
        self.assertEqual((r["visible"], r["title"], r["date"]), (True, "GUAI", "2025-11-11"))
        self.assertTrue(index.refresh_requested())

    def test_masquer_couverture_et_retraits(self, _g):
        aid = self.album.pk
        a, b = Photo.objects.filter(album=self.album)[:2]
        r = self.phot.patch(f"/api/photos/gestion/albums/{aid}", {"cover": b.pk}, format="json").json()
        self.assertEqual(r["cover_id"], b.pk)
        self.phot.patch(f"/api/photos/gestion/photos/{b.pk}", {"hidden": True}, format="json")
        self.assertIsNone(Album.objects.get().cover_id)  # couverture masquée = retirée
        self.assertEqual(self.pg.get(f"/api/photos/albums/{aid}").json()["total"], 2)
        page = self.phot.get(f"/api/photos/gestion/albums/{aid}").json()
        self.assertEqual((page["total"], page["album"]["hidden"]), (3, 1))
        # Demande de retrait d'un PG, refusée en remettant la photo.
        self.pg.post(f"/api/photos/{a.pk}/retrait", {"reason": "flou"}, format="json")
        rr = self.phot.get("/api/photos/gestion/retraits").json()
        self.assertEqual([x["reason"] for x in rr["pending"]], ["flou"])
        self.assertNotIn("user", rr["pending"][0])  # pas le nom de qui demande
        self.phot.patch(f"/api/photos/gestion/photos/{a.pk}", {"hidden": False}, format="json")
        req = RemovalRequest.objects.get()
        self.assertEqual((req.status, req.handled_by), (RemovalRequest.REFUSED, self.phot_user))
        # Nouvelle demande, confirmée.
        self.pg.post(f"/api/photos/{a.pk}/retrait", {}, format="json")
        req = RemovalRequest.objects.get(status=RemovalRequest.PENDING)
        r = self.phot.post(f"/api/photos/gestion/retraits/{req.pk}", {"action": "accept"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Photo.objects.get(pk=a.pk).hidden)
        self.assertEqual(RemovalRequest.objects.get(pk=req.pk).status, RemovalRequest.ACCEPTED)
        self.assertEqual(self.pg.get("/api/photos/gestion/retraits").status_code, 403)

    def test_actualiser(self, _g):
        self.assertEqual(self.phot.post("/api/photos/gestion/actualiser").status_code, 200)
        self.assertTrue(index.refresh_requested())


class ClientTests(TestCase):
    @override_settings(PHOTOS={**settings.PHOTOS, "NAS_URL": "https://nas.test", "NAS_USER": "u", "NAS_PASSWORD": "p"})
    def test_session_expiree_reconnexion(self):
        c = nas.Client()
        answers = iter([{"success": True, "data": {"sid": "s1"}},
                        {"success": False, "error": {"code": 119}},
                        {"success": True, "data": {"sid": "s2"}},
                        {"success": True, "data": {"total": 1, "files": [{"path": "/x/a.jpg", "name": "a.jpg"}]}}])
        resp = mock.Mock()
        resp.json.side_effect = lambda: next(answers)
        with mock.patch.object(c.http, "post", return_value=resp) as post:
            c.login()
            self.assertEqual([e.name for e in c.list("/x")], ["a.jpg"])
        self.assertEqual(c.sid, "s2")
        methods = [k.kwargs["data"]["method"] for k in post.call_args_list]
        self.assertEqual(methods, ["login", "list", "login", "list"])
        # Le mot de passe passe dans le corps, jamais dans l'URL.
        self.assertEqual(post.call_args_list[0].args, ("https://nas.test/webapi/entry.cgi",))

    def test_non_configure(self):
        self.assertFalse(nas.configured())
        with self.assertRaises(nas.NasError):
            nas.Client()


class RefreshButtonTests(Base):
    def test_bouton_actualiser(self):
        from django.contrib.auth import get_user_model

        admin_user = get_user_model().objects.create_superuser("chef", "chef@example.org", "x")
        c = self.client
        c.force_login(admin_user)
        r = c.get("/admin/photos/album/")
        self.assertContains(r, "Actualiser maintenant")
        self.assertContains(r, "Dernière actualisation : jamais")
        self.assertFalse(index.refresh_requested())
        r = c.post("/admin/photos/album/actualiser/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(index.refresh_requested(clear=True))
        self.assertFalse(index.refresh_requested())
        index.run()
        self.assertIsNotNone(index.last_run())
