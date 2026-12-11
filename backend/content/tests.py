from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework.test import APIClient
from django.test import TestCase, override_settings

from accounts.backends import sync_user
from accounts.providers.mock import MOCK_USERS

from .models import Event, News


def client_for(username):
    c = APIClient()
    c.force_authenticate(sync_user(MOCK_USERS[username]))
    return c


class NewsPermissionTests(TestCase):
    def test_resident_reads_but_cannot_publish(self):
        News.objects.create(title="Coupure wifi")
        c = client_for("pg")
        self.assertEqual(len(c.get("/api/news").json()), 1)
        self.assertEqual(c.post("/api/news", {"title": "x"}, format="json").status_code, 403)

    def test_comm_publishes_and_edits_own(self):
        c = client_for("comm")
        r = c.post("/api/news", {"title": "Fin'ss du BDE", "body": "samedi", "pinned": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["can_edit"])
        nid = r.json()["id"]
        self.assertEqual(c.patch(f"/api/news/{nid}", {"title": "Fin'ss !"}, format="json").status_code, 200)

    def test_comm_cannot_edit_others_but_admin_can(self):
        other = sync_user(MOCK_USERS["admin"])
        n = News.objects.create(title="Rézal", author=other)
        self.assertEqual(client_for("comm").delete(f"/api/news/{n.id}").status_code, 403)
        n2 = News.objects.create(title="Comm", author=sync_user(MOCK_USERS["comm"]))
        self.assertEqual(client_for("admin").delete(f"/api/news/{n2.id}").status_code, 204)

    def test_pinned_first(self):
        News.objects.create(title="vieille épinglée", pinned_until=timezone.now() + timedelta(days=1))
        News.objects.create(title="plus épinglée", pinned_until=timezone.now() - timedelta(minutes=1))
        News.objects.create(title="récente")
        data = client_for("pg").get("/api/news").json()
        self.assertEqual([n["title"] for n in data], ["vieille épinglée", "récente", "plus épinglée"])
        self.assertEqual([n["pinned"] for n in data], [True, False, False])
        self.assertIsNone(data[2]["pinned_until"])
        pinned = client_for("pg").get("/api/news?pinned=1").json()
        self.assertEqual([n["title"] for n in pinned], ["vieille épinglée"])


@override_settings(KINAPP_INFOS={"PUBLISHER_ROLES": {"admin", "zio", "zikfet", "comm"},
                                 "PINNER_ROLES": {"admin", "comm"}, "PIN_MAX_DAYS": 7})
class InfoPinTests(TestCase):
    def test_pin_defaults_to_max_days_and_can_renew(self):
        c = client_for("comm")
        r = c.post("/api/news", {"title": "Coupure d'eau", "body": "mardi", "pinned": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        n = News.objects.get(pk=r.json()["id"])
        self.assertAlmostEqual((n.pinned_until - timezone.now()).total_seconds(), 7 * 86400, delta=60)
        News.objects.filter(pk=n.pk).update(pinned_until=timezone.now() - timedelta(hours=1))
        self.assertFalse(c.get(f"/api/news/{n.pk}").json()["pinned"])
        self.assertTrue(c.patch(f"/api/news/{n.pk}", {"pinned": True}, format="json").json()["pinned"])
        self.assertFalse(c.patch(f"/api/news/{n.pk}", {"pinned": False}, format="json").json()["pinned"])

    def test_end_date_limited(self):
        c = client_for("comm")
        soon = (timezone.now() + timedelta(days=2)).isoformat()
        r = c.post("/api/news", {"title": "a", "pinned": True, "pinned_until": soon}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        late = (timezone.now() + timedelta(days=9)).isoformat()
        self.assertEqual(c.post("/api/news", {"title": "b", "pinned_until": late}, format="json").status_code, 400)
        past = (timezone.now() - timedelta(days=1)).isoformat()
        self.assertEqual(c.post("/api/news", {"title": "c", "pinned_until": past}, format="json").status_code, 400)

    def test_publisher_without_pin_right(self):
        c = client_for("zikfet")  # publie, mais n'épingle pas avec ce réglage
        self.assertEqual(c.post("/api/news", {"title": "Kfet fermée"}, format="json").status_code, 201)
        r = c.post("/api/news", {"title": "Kfet fermée", "pinned": True}, format="json")
        self.assertEqual(r.status_code, 400)
        me = c.get("/api/me").json()
        self.assertTrue(me["can_post_info"])
        self.assertFalse(me["can_pin_info"])

    def test_author_format(self):
        c = client_for("comm")
        r = c.post("/api/news", {"title": "Objet"}, format="json")
        self.assertEqual(r.json()["author"]["line"], 'Camille Martin "Kom\' 87"')

    def test_zikfet_publishes_events(self):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        r = client_for("zikfet").post("/api/events", {"title": "Soirée", "start": start}, format="json")
        self.assertEqual(r.status_code, 201, r.content)


class EventTests(TestCase):
    def test_list_upcoming_and_range(self):
        now = timezone.now()
        Event.objects.create(title="passé", start=now - timedelta(days=3))
        Event.objects.create(title="bientôt", start=now + timedelta(days=1))
        Event.objects.create(title="loin", start=now + timedelta(days=40))
        c = client_for("pg")
        self.assertEqual([e["title"] for e in c.get("/api/events").json()], ["bientôt", "loin"])
        to = (timezone.localdate() + timedelta(days=7)).isoformat()
        self.assertEqual([e["title"] for e in c.get(f"/api/events?to={to}").json()], ["bientôt"])
        self.assertEqual(c.get("/api/events/next").json()["title"], "bientôt")
        self.assertEqual(c.get("/api/events?from=pas-une-date").status_code, 400)

    def test_end_before_start_rejected(self):
        start = timezone.now() + timedelta(days=1)
        r = client_for("comm").post(
            "/api/events", {"title": "AG", "start": start.isoformat(), "end": (start - timedelta(hours=1)).isoformat()}, format="json"
        )
        self.assertEqual(r.status_code, 400)

    def test_week_range_keeps_overlapping_events(self):
        monday = timezone.make_aware(datetime(2026, 11, 30))
        Event.objects.create(title="veille", start=monday - timedelta(hours=3), end=monday + timedelta(hours=2))
        Event.objects.create(title="finie avant", start=monday - timedelta(hours=5), end=monday - timedelta(hours=1))
        Event.objects.create(title="mardi", start=monday + timedelta(days=1, hours=10))
        Event.objects.create(title="lundi suivant", start=monday + timedelta(days=7, hours=10))
        titles = [e["title"] for e in client_for("pg").get("/api/events?from=2026-11-30&to=2026-12-06").json()]
        self.assertEqual(titles, ["veille", "mardi"])

    def test_source_defaults_to_kinapp_and_filters(self):
        start = timezone.now() + timedelta(days=1)
        r = client_for("comm").post("/api/events", {"title": "AG", "start": start.isoformat(), "source": "ecole"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["source"], "kinapp")
        Event.objects.create(title="Cours de méca", start=start, source="ecole", external_id="c-1")
        c = client_for("pg")
        self.assertEqual([e["title"] for e in c.get("/api/events?source=ecole").json()], ["Cours de méca"])

    def test_imported_events_are_read_only(self):
        ev = Event.objects.create(title="Cours", start=timezone.now() + timedelta(days=1), source="ecole", external_id="c-2")
        c = client_for("admin")
        self.assertFalse(c.get(f"/api/events/{ev.id}").json()["can_edit"])
        self.assertEqual(c.patch(f"/api/events/{ev.id}", {"title": "x"}, format="json").status_code, 403)
        self.assertEqual(c.delete(f"/api/events/{ev.id}").status_code, 403)


# --- Audiences (« Publier pour » : prom's 225, 226, Cercle) -------------------------

from unittest import mock  # noqa: E402

from .models import Audience  # noqa: E402

# Groupes LDAP simulés : pg est à Com_int, zikfet au Cercle.
GROUPS = {"com_int": {"pg"}, "team_cercle": {"zikfet"}, "zt_cercle": set()}


def set_proms(username, proms):
    user = sync_user(MOCK_USERS[username])
    user.profile.custom_proms = proms
    user.profile.save()
    return user


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class AudienceTests(TestCase):
    def test_start_audiences_exist(self, _):
        self.assertEqual(
            list(Audience.objects.values_list("key", "kind", "value")),
            [("224", "proms", "224"), ("225", "proms", "225"), ("226", "proms", "226"),
             ("cercle", "group", "team_cercle")],
        )
        self.assertEqual(set(Audience.objects.filter(open_to_publishers=True).values_list("key", flat=True)),
                         {"224", "225", "226"})

    def test_rezal_publishes_for_proms_only(self, _):
        self.assertEqual(
            {a.key for a in Audience.objects.all() if "team_rezal" in a.publisher_group_set()}, {"224", "225", "226"}
        )

    def test_me_lists_allowed_audiences(self, _):
        me = client_for("pg").get("/api/me").json()
        self.assertEqual([a["key"] for a in me["info_audiences"]], ["224", "225", "226", "cercle"])
        self.assertTrue(me["can_post_info"])
        self.assertFalse(me["can_post_info_everyone"])
        # zikfet publie pour tout le monde : les prom's lui sont ouvertes, pas le Cercle.
        me = client_for("zikfet").get("/api/me").json()
        self.assertEqual([a["key"] for a in me["info_audiences"]], ["224", "225", "226"])
        self.assertTrue(me["can_post_info_everyone"])

    def test_audience_publisher_without_choice_is_private(self, _):
        c = client_for("pg")
        r = c.post("/api/news", {"title": "Pour moi"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["only_author"])
        self.assertEqual([n["title"] for n in c.get("/api/news").json()], ["Pour moi"])
        self.assertEqual(client_for("admin").get("/api/news").json(), [])
        r = c.post("/api/news", {"title": "Bi-prom's", "audiences": ["225", "226"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([a["key"] for a in r.json()["audiences"]], ["225", "226"])

    def test_others_cannot_target(self, _):
        # zikfet cible une prom's (ouverte à tous les publieurs) mais pas le Cercle.
        c = client_for("zikfet")
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["225"]}, format="json").status_code, 201)
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 400)
        self.assertEqual(client_for("pg").post("/api/news", {"title": "x", "audiences": ["nope"]}, format="json").status_code, 400)

    def test_resident_without_rights_is_refused(self, _):
        with mock.patch("content.audiences.ldap_groups", return_value={}):
            r = client_for("pg").post("/api/news", {"title": "x", "audiences": ["225"]}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_only_targets_and_author_see(self, _):
        set_proms("comm", "Bo225")
        set_proms("admin", "226")
        r = client_for("pg").post("/api/news", {"title": "Pour les 225", "audiences": ["225"]}, format="json")
        nid = r.json()["id"]
        News.objects.create(title="Pour tous")
        titles = lambda u: [n["title"] for n in client_for(u).get("/api/news").json()]  # noqa: E731
        self.assertIn("Pour les 225", titles("comm"))
        self.assertIn("Pour les 225", titles("pg"))  # l'auteur
        self.assertNotIn("Pour les 225", titles("admin"))
        self.assertIn("Pour tous", titles("admin"))
        self.assertEqual(client_for("admin").get(f"/api/news/{nid}").status_code, 404)

    def test_group_audience(self, _):
        client_for("pg").post("/api/news", {"title": "Cercle", "audiences": ["cercle"]}, format="json")
        self.assertEqual([n["title"] for n in client_for("zikfet").get("/api/news").json()], ["Cercle"])
        self.assertEqual(client_for("comm").get("/api/news").json(), [])

    def test_members_can_publish_to_their_group(self, _):
        a = Audience.objects.get(key="cercle")
        a.publisher_groups = ""
        a.save()
        c = client_for("zikfet")
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 400)
        a.members_can_publish = True
        a.save()
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 201)

    def test_multipart_blank_means_everyone(self, _):
        c = client_for("comm")
        r = c.post("/api/news", {"title": "Tous", "audiences": ""}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["audiences"], [])
        r = client_for("pg").post("/api/news", {"title": "x", "audiences": ["225", "cercle"]}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([a["key"] for a in r.json()["audiences"]], ["225", "cercle"])


# --- Zidents de boquette (Audience.publisher_users) -------------------------------

ZT_GROUPS = {"team_elec": {"zikfet", "comm"}}


@mock.patch("content.audiences.ldap_groups", return_value=ZT_GROUPS)
class ZtBoquetteTests(TestCase):
    """pg est Zt Elec (dans publisher_users), zikfet et comm sont membres de team_elec."""

    def setUp(self):
        Audience.objects.create(key="elec", label="Elec", kind="group", value="team_elec", publisher_users="PG, autre", order=40)

    def test_zt_gets_his_boquette(self, _):
        me = client_for("pg").get("/api/me").json()
        # sa boquette et toutes les prom's, pas le Cercle
        self.assertEqual([a["key"] for a in me["info_audiences"]], ["224", "225", "226", "elec"])
        self.assertTrue(me["can_publish"])
        self.assertFalse(me["can_publish_everyone"])
        self.assertNotIn("elec", [a["key"] for a in client_for("zikfet").get("/api/me").json()["info_audiences"]])

    def test_event_for_boquette(self, _):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        c = client_for("pg")
        r = c.post("/api/events", {"title": "Réu Elec", "start": start, "audiences": ["elec"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["audiences"], [{"key": "elec", "label": "Elec"}])
        self.assertTrue(r.json()["can_edit"])
        seen = lambda u: [e["title"] for e in client_for(u).get("/api/events").json()]  # noqa: E731
        self.assertEqual(seen("zikfet"), ["Réu Elec"])
        self.assertEqual(seen("pg"), ["Réu Elec"])
        self.assertEqual(seen("admin"), [])
        self.assertIn(client_for("admin").get("/api/events/next").content, (b"", b"null"))
        # pas le droit de publier un événement pour tout le monde ni pour une autre audience
        self.assertTrue(c.post("/api/events", {"title": "Perso", "start": start}, format="json").json()["only_author"])
        self.assertEqual(seen("zikfet"), ["Réu Elec"])
        self.assertEqual(
            c.post("/api/events", {"title": "x", "start": start, "audiences": ["cercle"]}, format="json").status_code, 400
        )

    def test_info_for_boquette(self, _):
        r = client_for("pg").post("/api/news", {"title": "Coupure", "audiences": ["elec"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([n["title"] for n in client_for("comm").get("/api/news").json()], ["Coupure"])
        self.assertEqual(client_for("admin").get("/api/news").json(), [])

    def test_unchecking_makes_private(self, _):
        c = client_for("pg")
        nid = c.post("/api/news", {"title": "x", "audiences": ["elec"]}, format="json").json()["id"]
        r = c.patch(f"/api/news/{nid}", {"audiences": []}, format="json")
        self.assertTrue(r.json()["only_author"])
        self.assertEqual(client_for("comm").get("/api/news").json(), [])

    def test_everyone_publishers_unchanged(self, _):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        r = client_for("comm").post("/api/events", {"title": "AG", "start": start}, format="json")
        self.assertFalse(r.json()["only_author"])
        self.assertEqual([e["title"] for e in client_for("admin").get("/api/events").json()], ["AG"])

    def test_private_info_sends_no_push(self, _):
        from notifs import push

        n = News.objects.create(title="x", only_author=True)
        self.assertEqual(push.recipients(n, False), [])


@mock.patch("content.audiences.ldap_groups", return_value={"zt_cercle": {"pg"}, "team_cercle": set()})
class CercleHiddenFromAdminsTests(TestCase):
    """Les admins Kinapp (Rézal) ne publient ni ne lisent pour le Cercle, /admin compris."""

    def test_admin_cannot_read_or_target_cercle(self, _):
        from django.contrib.admin.sites import site

        nid = client_for("pg").post("/api/news", {"title": "Cercle", "audiences": ["cercle"]}, format="json").json()["id"]
        admin_client = client_for("admin")
        self.assertEqual(admin_client.get(f"/api/news/{nid}").status_code, 404)
        self.assertNotIn("cercle", [a["key"] for a in admin_client.get("/api/me").json()["info_audiences"]])
        self.assertEqual(
            admin_client.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 400
        )
        request = mock.Mock(user=sync_user(MOCK_USERS["admin"]))
        self.assertFalse(site._registry[News].get_queryset(request).filter(pk=nid).exists())


class LdapGroupsParsingTests(TestCase):
    def test_username_of_dn(self):
        from .audiences import _username_of

        self.assertEqual(_username_of("cn=Clio,ou=users,dc=rezal,dc=fr"), "clio")
        self.assertEqual(_username_of("cn=admin,dc=rezal,dc=fr"), "admin")
        self.assertEqual(_username_of("o=x"), "")


class ZtKifekoiTests(TestCase):
    def test_club_slug_matches_ldap_groups(self):
        from .management.commands.zt_boquettes import club_slug

        for club, slug in [("Moüsse Trad'ss", "mousse_tradss"), ("&K'r", "ekr"), ("Gorgu & Archimède", "gorgu_archimede"),
                           ("Paf à l'hair", "paf_a_lhair"), ("Coin²", "coin2"), ("Pineur / Zchineur", "pineur_zchineur")]:
            self.assertEqual(club_slug(club), slug)

    def test_zidents_reads_zt_zte_vzt(self):
        from .management.commands.zt_boquettes import zidents

        book = {"BOQUETTES": [
            ["Elec", "", "", "", "BB", "", "", ""],
            ["Zt", "Ana Bel", "x", "06", "RBE", "Cid Dor", "", ""],
            ["Vzte Sound", "Eva Fal", "", "", "Membre", "Gil Hu", "", ""],
        ]}
        self.assertEqual(
            {c: [n for _, n, _ in p] for c, p in zidents(book).items()}, {"Elec": ["Ana Bel", "Eva Fal"]}
        )


import io  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from PIL import Image  # noqa: E402

from .models import NewsImage  # noqa: E402


def jpeg(w=3000, h=2000, orientation=None, name="p.jpg"):
    img = Image.new("RGB", (w, h), (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "Fabricant"  # Make : métadonnée qui doit disparaître
    exif[0x8825] = {2: (48.0, 51.0, 0.0)}  # GPS
    if orientation:
        exif[0x0112] = orientation
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif, quality=95)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


class InfoPhotosTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def post(self, files, **extra):
        return client_for("comm").post("/api/news", {"title": "Photos", "images": files, **extra}, format="multipart")

    def test_compressed_webp_without_metadata_and_rotated(self):
        r = self.post([jpeg(orientation=6), jpeg(1000, 800)])
        self.assertEqual(r.status_code, 201, r.content)
        pics = r.json()["images"]
        self.assertEqual(len(pics), 2)
        self.assertEqual(r.json()["image"], pics[0]["url"])
        first = NewsImage.objects.get(id=pics[0]["id"])
        with Image.open(first.image.path) as im:
            self.assertEqual(im.format, "WEBP")
            self.assertEqual(im.size, (1365, 2048))  # tourné de 90° puis réduit
            self.assertFalse(im.getexif())
            self.assertNotIn("exif", im.info)
        self.assertRegex(first.image.name, r"^news/\d{4}/\d{2}/[0-9a-f]{32}\.webp$")
        # seuls les fichiers compressés sont dans les media
        names = [p.name for p in __import__("pathlib").Path(self.media).rglob("*") if p.is_file()]
        self.assertEqual(len(names), 2)
        self.assertTrue(all(n.endswith(".webp") for n in names))

    def test_not_an_image_is_refused(self):
        fake = SimpleUploadedFile("x.jpg", b"<?php echo 1; ?>", content_type="image/jpeg")
        r = self.post([fake])
        self.assertEqual(r.status_code, 400)
        self.assertFalse(News.objects.exists())

    @override_settings(KINAPP_INFOS={**__import__("django.conf").conf.settings.KINAPP_INFOS, "IMAGE_MAX_MB": 1})
    def test_too_heavy(self):
        big = SimpleUploadedFile("b.jpg", b"\xff" * (1024 * 1024 + 1), content_type="image/jpeg")
        self.assertEqual(self.post([big]).status_code, 400)

    def test_ten_max_and_edit(self):
        r = self.post([jpeg(100, 100, name=f"{i}.jpg") for i in range(11)])
        self.assertEqual(r.status_code, 400)
        r = self.post([jpeg(100, 100, name=f"{i}.jpg") for i in range(9)])
        self.assertEqual(r.status_code, 201, r.content)
        nid, pics = r.json()["id"], r.json()["images"]
        c = client_for("comm")
        r = c.patch(f"/api/news/{nid}", {"images": [jpeg(100, 100), jpeg(100, 100)]}, format="multipart")
        self.assertEqual(r.status_code, 400)
        r = c.patch(
            f"/api/news/{nid}", {"images": [jpeg(100, 100), jpeg(100, 100)], "remove_images": [pics[0]["id"]]},
            format="multipart",
        )
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.json()["images"]), 10)
        self.assertNotIn(pics[0]["id"], [p["id"] for p in r.json()["images"]])
        path = NewsImage.objects.filter(news_id=nid).first().image.path
        c.delete(f"/api/news/{nid}")
        self.assertFalse(__import__("os").path.exists(path))
        self.assertFalse(NewsImage.objects.exists())
