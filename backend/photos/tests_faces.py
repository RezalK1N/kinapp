"""« Mes photos » : liste des autorisés tenue par les admins, photos de référence des PG."""
import io
import shutil
import tarfile
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from content.models import ActionLog
from content.tests import MOCK_USERS, client_for, sync_user

from . import faces, selfies
from .faces import allowed
from .models import FaceAccess, FaceSelfie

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

    def test_export_only_accepted(self, _):
        def export():
            raw = io.BytesIO()
            out = mock.Mock(buffer=raw, isatty=lambda: False)
            with mock.patch("sys.stdout", out):
                call_command("visages_export", stderr=io.StringIO())
            raw.seek(0)
            with tarfile.open(fileobj=raw) as tar:
                return tar.getnames()

        self.add()
        self.assertEqual(export(), [])
        FaceAccess.objects.update(status="accepted")
        self.assertEqual(export(), ["pg/1.webp", "pg/2.webp"])
        self.assertIsNone(selfies.read(FaceSelfie(file="absent")))
