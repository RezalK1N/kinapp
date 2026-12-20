import io
import json
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.models import Profile
from accounts.providers.mock import MOCK_USERS

from . import office, paths, secret
from .models import DriveSession, OfficeSession

DRIVE = {**settings.DRIVE, "ENABLED": True, "NAS_URL": "https://nas.test:5001", "NAS_FINGERPRINT": ""}
OFFICE = {**settings.ONLYOFFICE, "INTERNAL_URL": "http://office", "JWT_SECRET": "s3cret",
          "PUBLIC_PATH": "/office", "CALLBACK_BASE": "http://api:7746"}
LEGAL = {**settings.KINAPP_LEGAL, "TERMS_VERSION": "1"}


class Resp:
    def __init__(self, body=None, content=b"", ctype="application/json", status=200):
        self.body, self.content, self.status_code = body, content, status
        self.headers = {"Content-Type": ctype, "Content-Length": str(len(content))}

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(str(self.status_code))

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body

    def iter_content(self, n):
        yield self.content

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def ok(data=None):
    return Resp({"success": True, "data": data or {}})


def err(code):
    return Resp({"success": False, "error": {"code": code}})


class FakeNas:
    """Faux NAS : un PG « pg » (mot de passe kinapp), deux dossiers d'équipe."""

    def __init__(self):
        self.calls = []
        self.files = {"/drive rezal/compte-rendu.docx": b"DOCX", "/drive rezal/photo.jpg": b"JPG"}
        self.mtime = 100
        self.login_code = None
        self.expired = False

    def session(self):
        fake = mock.Mock()
        fake.post.side_effect = self.post
        fake.headers = {}
        return fake

    def post(self, url, data=None, headers=None, timeout=None, stream=False):
        if hasattr(data, "read"):  # envoi multipart
            raw = data.read(10 ** 9)
            fields = dict(
                (part.split(b'name="')[1].split(b'"')[0].decode(), part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0])
                for part in raw.split(b"--" + data.boundary.encode())[1:-1])
            q = {k: v.decode(errors="replace") for k, v in fields.items() if k != "file"}
            fname = raw.split(b'filename="')[1].split(b'"')[0].decode()
            q.update(api="SYNO.FileStation.Upload", method="upload", _file=fields["file"], _name=fname)
            # Comme DSM : le jeton d'un envoi se lit dans l'adresse, pas dans le formulaire.
            q["_sid"] = parse_qs(urlsplit(url).query).get("_sid", [None])[0]
        else:
            q = dict(data or {})
        self.calls.append(q)
        if q.get("api") == "SYNO.API.Auth" and q.get("method") == "login":
            if self.login_code:
                return err(self.login_code)
            return ok({"sid": "SID-SECRET"})
        if q.get("api") == "SYNO.API.Auth":
            return ok()
        if self.expired:
            return err(119)
        assert q.get("_sid") == "SID-SECRET", q
        api, method = q["api"], q["method"]
        if (api, method) == ("SYNO.FileStation.List", "list_share"):
            return ok({"shares": [
                {"name": "drive rezal", "path": "/drive rezal", "additional": {"perm": {"acl": {"write": True}}}},
                {"name": "For_PG", "path": "/For_PG", "additional": {"perm": {"acl": {"write": False}}}},
                {"name": "@tmp", "path": "/@tmp"}]})
        if (api, method) == ("SYNO.FileStation.List", "list"):
            files = [{"name": "Zoé", "path": "/drive rezal/Zoé", "isdir": True},
                     {"name": "#recycle", "path": "/drive rezal/#recycle", "isdir": True}]
            files += [{"name": p.rsplit("/", 1)[1], "path": p, "isdir": False,
                       "additional": {"size": len(c), "time": {"mtime": self.mtime}}}
                      for p, c in self.files.items() if p.startswith(q["folder_path"] + "/")]
            return ok({"files": files, "total": len(files)})
        if (api, method) == ("SYNO.FileStation.List", "getinfo"):
            p = json.loads(q["path"])[0]
            writable = p.startswith("/drive rezal")
            if p in self.files:
                return ok({"files": [{"name": p.rsplit("/", 1)[1], "path": p, "isdir": False, "additional": {
                    "size": len(self.files[p]), "time": {"mtime": self.mtime},
                    "perm": {"acl": {"write": writable}}}}]})
            return ok({"files": [{"name": p.rsplit("/", 1)[-1], "path": p, "isdir": True,
                                  "additional": {"perm": {"acl": {"write": writable}}}}]})
        if (api, method) == ("SYNO.FileStation.Download", "download"):
            if q["path"] not in self.files:
                return err(408)
            return Resp(content=self.files[q["path"]], ctype="application/octet-stream")
        if (api, method) == ("SYNO.FileStation.Thumb", "get"):
            return Resp(content=b"IMG", ctype="image/jpeg")
        if (api, method) == ("SYNO.FileStation.Upload", "upload"):
            p = f"{q['path']}/{q['_name']}"
            if not q["path"].startswith("/drive rezal"):
                return err(407)
            if p in self.files and q["overwrite"] != "true":
                return err(1805)
            self.files[p] = q["_file"]
            return ok()
        if (api, method) == ("SYNO.FileStation.CreateFolder", "create"):
            folder, name = json.loads(q["folder_path"])[0], json.loads(q["name"])[0]
            return ok({"folders": [{"name": name, "path": f"{folder}/{name}"}]})
        raise AssertionError(f"appel inattendu {api} {method}")


@override_settings(DRIVE=DRIVE, ONLYOFFICE=OFFICE, KINAPP_LEGAL=LEGAL)
class DriveTests(TestCase):
    def setUp(self):
        caches["shared"].clear()
        self.nas = FakeNas()
        p = mock.patch("drive.nas._session", side_effect=self.nas.session)
        p.start()
        self.addCleanup(p.stop)
        self.user = sync_user(MOCK_USERS["pg"])
        Profile.objects.filter(user=self.user).update(terms_version="1")
        self.c = APIClient()
        self.c.force_authenticate(self.user)

    def connect(self, password="kinapp", **extra):
        return self.c.post("/api/drive/connect", {"password": password, **extra}, format="json")

    def logins(self):
        return [q for q in self.nas.calls if q.get("method") == "login"]

    def test_mauvais_mot_de_passe_ne_part_pas_au_nas(self):
        r = self.connect("faux")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.logins(), [])
        self.assertFalse(DriveSession.objects.exists())

    def test_connexion_garde_seulement_le_jeton_chiffre(self):
        r = self.connect()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.logins()[0]["account"], "pg")
        s = DriveSession.objects.get(user=self.user)
        self.assertNotIn("SID-SECRET", s.sid_encrypted)
        self.assertEqual(secret.decrypt(s.sid_encrypted), "SID-SECRET")
        self.assertTrue(self.c.get("/api/drive/status").json()["connected"])

    def test_refus_du_nas_limite_les_essais(self):
        self.nas.login_code = 400
        self.assertEqual(self.connect().status_code, 403)
        self.assertEqual(self.connect().status_code, 403)
        self.assertEqual(self.connect().status_code, 429)
        self.assertEqual(len(self.logins()), 2)

    def test_double_authentification(self):
        self.nas.login_code = 403
        r = self.connect()
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["code"], "otp_required")

    def test_ip_bloquee_suspend_les_connexions(self):
        self.nas.login_code = 407
        self.assertEqual(self.connect().status_code, 503)
        self.nas.login_code = None
        self.assertEqual(self.connect().status_code, 503)
        self.assertEqual(len(self.logins()), 1)

    def test_sans_connexion_le_drive_demande_le_mot_de_passe(self):
        r = self.c.get("/api/drive/spaces")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["code"], "drive_login")

    def test_espaces_et_liste(self):
        self.connect()
        spaces = self.c.get("/api/drive/spaces").json()["spaces"]
        self.assertEqual([s["name"] for s in spaces], ["drive rezal", "For_PG"])
        self.assertTrue(spaces[0]["writable"])
        r = self.c.get("/api/drive/list", {"path": "/drive rezal"}).json()
        self.assertEqual([i["name"] for i in r["items"]], ["Zoé", "compte-rendu.docx", "photo.jpg"])
        self.assertTrue(r["writable"])

    def test_chemins_refuses(self):
        self.connect()
        for bad in ["/drive rezal/../autre", "drive rezal", "/a/\x00b", ""]:
            self.assertEqual(self.c.get("/api/drive/list", {"path": bad}).status_code, 400, bad)

    def test_session_expiree(self):
        self.connect()
        self.nas.expired = True
        r = self.c.get("/api/drive/spaces")
        self.assertEqual(r.status_code, 401)
        self.assertFalse(DriveSession.objects.exists())

    def test_telechargement_en_piece_jointe(self):
        self.connect()
        r = self.c.get("/api/drive/download", {"path": "/drive rezal/photo.jpg"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), b"JPG")
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertEqual(r["Content-Type"], "application/octet-stream")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertIn("sandbox", r["Content-Security-Policy"])

    def test_limite_de_telechargements(self):
        self.connect()
        with override_settings(DRIVE={**DRIVE, "DOWNLOADS_PER_DAY": 1}):
            self.assertEqual(self.c.get("/api/drive/download", {"path": "/drive rezal/photo.jpg"}).status_code, 200)
            self.assertEqual(self.c.get("/api/drive/download", {"path": "/drive rezal/photo.jpg"}).status_code, 429)

    def test_envoi_sans_ecraser(self):
        self.connect()
        f = SimpleUploadedFile("compte-rendu.docx", b"NOUVEAU")
        r = self.c.post("/api/drive/upload", {"path": "/drive rezal", "file": f}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["item"]["name"], "compte-rendu (2).docx")
        self.assertEqual(self.nas.files["/drive rezal/compte-rendu.docx"], b"DOCX")
        self.assertEqual(self.nas.files["/drive rezal/compte-rendu (2).docx"], b"NOUVEAU")

    def test_refus_119_avec_session_valide_ne_deconnecte_pas(self):
        self.connect()
        real = self.nas.post

        def upload_119(url, data=None, **kw):
            if hasattr(data, "read"):
                return err(119)
            return real(url, data=data, **kw)

        self.nas.post = upload_119
        r = self.c.post("/api/drive/upload", {"path": "/drive rezal", "file": SimpleUploadedFile("a.txt", b"x")},
                        format="multipart")
        self.nas.post = real
        self.assertEqual(r.status_code, 502, r.content)
        self.assertTrue(DriveSession.objects.filter(user=self.user).exists())

    def test_envoi_refuse_par_le_nas(self):
        self.connect()
        f = SimpleUploadedFile("a.txt", b"x")
        r = self.c.post("/api/drive/upload", {"path": "/For_PG", "file": f}, format="multipart")
        self.assertEqual(r.status_code, 403)

    def test_envoi_trop_lourd(self):
        self.connect()
        with override_settings(DRIVE={**DRIVE, "UPLOAD_MAX_MB": 0}):
            f = SimpleUploadedFile("a.txt", b"x")
            self.assertEqual(self.c.post("/api/drive/upload", {"path": "/drive rezal", "file": f},
                                         format="multipart").status_code, 413)

    def test_nouveau_dossier(self):
        self.connect()
        r = self.c.post("/api/drive/mkdir", {"path": "/drive rezal", "name": "Soirée 2026"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["item"]["path"], "/drive rezal/Soirée 2026")
        self.assertEqual(self.c.post("/api/drive/mkdir", {"path": "/drive rezal", "name": "a/b"},
                                     format="json").status_code, 201)  # « b » seulement
        self.assertEqual(self.c.post("/api/drive/mkdir", {"path": "/drive rezal", "name": ".."},
                                     format="json").status_code, 400)

    def test_deconnexion_ferme_la_session_nas(self):
        self.connect()
        self.c.post("/api/drive/disconnect")
        self.assertFalse(DriveSession.objects.exists())
        self.assertEqual(self.nas.calls[-1]["method"], "logout")

    # --- éditeur de documents -------------------------------------------------------
    def open_doc(self, path="/drive rezal/compte-rendu.docx"):
        self.connect()
        return self.c.post("/api/drive/office/open", {"path": path}, format="json")

    def test_ouverture_signee(self):
        r = self.open_doc()
        self.assertEqual(r.status_code, 200, r.content)
        cfg = r.json()["config"]
        self.assertEqual(cfg["editorConfig"]["mode"], "edit")
        token = cfg.pop("token")
        self.assertEqual(secret.jwt_decode(token, "s3cret"), cfg)
        self.assertTrue(cfg["document"]["url"].startswith("http://api:7746/api/drive/office/file/"))

    def test_lecture_seule_sans_droit_ou_format_ancien(self):
        self.nas.files["/For_PG/guide.docx"] = b"D"
        self.nas.files["/drive rezal/vieux.doc"] = b"D"
        self.assertEqual(self.open_doc("/For_PG/guide.docx").json()["config"]["editorConfig"]["mode"], "view")
        self.assertEqual(self.open_doc("/drive rezal/vieux.doc").json()["config"]["editorConfig"]["mode"], "view")
        self.assertEqual(self.open_doc("/drive rezal/photo.jpg").status_code, 400)

    def file_url(self, r):
        return r.json()["config"]["document"]["url"].replace("http://api:7746", "")

    def signed(self, payload):
        return {"HTTP_AUTHORIZATION": "Bearer " + secret.jwt_encode(payload, "s3cret")}

    def test_le_serveur_de_documents_lit_le_fichier_avec_un_jeton_signe(self):
        url = self.file_url(self.open_doc())
        anon = APIClient()
        self.assertEqual(anon.get(url).status_code, 403)
        self.assertEqual(anon.get(url, HTTP_AUTHORIZATION="Bearer " + secret.jwt_encode({}, "autre")).status_code, 403)
        r = anon.get(url, **self.signed({}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), b"DOCX")

    def callback(self, r, payload):
        url = r.json()["config"]["editorConfig"]["callbackUrl"].replace("http://api:7746", "")
        return APIClient().post(url, payload, format="json", **self.signed({"payload": payload}))

    def test_enregistrement_sur_le_nas(self):
        r = self.open_doc()
        with mock.patch("drive.office.requests.get", return_value=Resp(content=b"MODIFIE", ctype="x")) as get:
            res = self.callback(r, {"status": 2, "url": "https://kinapp.test/office/cache/files/k/output.docx?md5=1",
                                    "key": "k"})
        self.assertEqual(res.json(), {"error": 0})
        get.assert_called_once()
        self.assertEqual(get.call_args[0][0], "http://office/cache/files/k/output.docx?md5=1")
        self.assertEqual(self.nas.files["/drive rezal/compte-rendu.docx"], b"MODIFIE")
        self.assertIsNotNone(OfficeSession.objects.get().saved)

    def test_enregistrement_a_cote_si_modifie_entre_temps(self):
        r = self.open_doc()
        self.nas.mtime = 200  # quelqu'un a changé le fichier sur le NAS
        with mock.patch("drive.office.requests.get", return_value=Resp(content=b"MODIFIE", ctype="x")):
            self.callback(r, {"status": 2, "url": "http://office/cache/files/k/output.docx"})
        self.assertEqual(self.nas.files["/drive rezal/compte-rendu.docx"], b"DOCX")
        self.assertTrue(any("modifié dans Kinapp" in p and p.endswith(".docx") for p in self.nas.files))

    def test_callback_refuse_une_adresse_etrangere(self):
        r = self.open_doc()
        with mock.patch("drive.office.requests.get") as get:
            res = self.callback(r, {"status": 2, "url": "http://169.254.169.254/latest/meta-data"})
        get.assert_not_called()
        self.assertEqual(res.json(), {"error": 1})

    def test_callback_non_signe_refuse(self):
        r = self.open_doc()
        url = r.json()["config"]["editorConfig"]["callbackUrl"].replace("http://api:7746", "")
        res = APIClient().post(url, {"status": 2, "url": "http://office/x"}, format="json")
        self.assertEqual(res.status_code, 403)


class UnitTests(TestCase):
    def test_jwt(self):
        t = secret.jwt_encode({"a": 1, "é": "ü"}, "k")
        self.assertEqual(secret.jwt_decode(t, "k"), {"a": 1, "é": "ü"})
        self.assertIsNone(secret.jwt_decode(t, "autre"))
        self.assertIsNone(secret.jwt_decode(t[:-2] + "xx", "k"))
        self.assertIsNone(secret.jwt_decode(secret.jwt_encode({"exp": 1}, "k"), "k"))

    def test_noms(self):
        self.assertEqual(paths.clean_name("C:\\Users\\x\\photo.jpg"), "photo.jpg")
        for bad in ["", "..", "a?b", "x" * 300, "a\nb"]:
            with self.assertRaises(paths.BadPath):
                paths.clean_name(bad)
        self.assertEqual(paths.clean_path("/drive rezal//Zoé/"), "/drive rezal/Zoé")

    @override_settings(ONLYOFFICE=OFFICE)
    def test_adresse_interne(self):
        self.assertEqual(office.internal_url("https://kinapp.rezal.fr/office/cache/a?x=1"), "http://office/cache/a?x=1")
        self.assertEqual(office.internal_url("http://office/cache/a"), "http://office/cache/a")
        self.assertIsNone(office.internal_url("http://evil.test/cache/a"))
        self.assertIsNone(office.internal_url("https://kinapp.rezal.fr/office/../api/x"))
        self.assertIsNone(office.internal_url("file:///etc/passwd"))
