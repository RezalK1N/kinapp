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


class InfoPinTests(TestCase):
    def setUp(self):
        from .models import PublishRole

        # Épinglage réservé à admin et comm (zikfet publie sans épingler).
        PublishRole.objects.filter(name="Bureau et admins").update(can_pin=False)
        PublishRole.objects.create(name="Épinglage", kinapp_roles="admin, comm", can_pin=True)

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
        self.assertEqual(r.json()["author"]["line"], "Kom' Martin 87")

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

    def test_resident_can_add_private_event_only(self):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        pg, other = client_for("pg"), client_for("admin")
        r = pg.post("/api/events", {"title": "Rdv perso", "start": start}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["only_author"])
        self.assertEqual(r.json()["status"], "published")
        eid = r.json()["id"]
        self.assertEqual([e["title"] for e in pg.get("/api/events").json()], ["Rdv perso"])
        self.assertEqual(other.get("/api/events").json(), [])
        self.assertEqual(pg.post("/api/events", {"title": "x", "start": start, "audiences": ["tous"]}, format="json").status_code, 400)
        self.assertEqual(pg.delete(f"/api/events/{eid}").status_code, 204)
        pub = Event.objects.create(title="Public", start=timezone.now() + timedelta(days=1), author=sync_user(MOCK_USERS["pg"]))
        self.assertEqual(pg.patch(f"/api/events/{pub.id}", {"title": "y"}, format="json").status_code, 403)

    def test_publisher_can_keep_event_for_self_only(self):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        admin, pg = client_for("admin"), client_for("pg")
        r = admin.post("/api/events", {"title": "Perso admin", "start": start, "audiences": ["moi"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["only_author"])
        self.assertEqual(pg.get("/api/events").json(), [])
        r = admin.post("/api/events", {"title": "x", "start": start, "audiences": ["moi", "tous"]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_imported_events_are_read_only(self):
        ev = Event.objects.create(title="Cours", start=timezone.now() + timedelta(days=1), source="ecole", external_id="c-2")
        c = client_for("admin")
        self.assertFalse(c.get(f"/api/events/{ev.id}").json()["can_edit"])
        self.assertEqual(c.patch(f"/api/events/{ev.id}", {"title": "x"}, format="json").status_code, 403)
        self.assertEqual(c.delete(f"/api/events/{ev.id}").status_code, 403)


# --- Audiences (« Publier pour » : prom's 224, 225, 226, Cercle) ------------------

from unittest import mock  # noqa: E402

from .models import Audience, Level, PublishRole, RoleRight  # noqa: E402

# Groupes LDAP simulés : pg est ZiO (zt_cercle), zikfet est au Cercle.
GROUPS = {"zt_cercle": {"pg"}, "team_cercle": {"zikfet"}, "com_int": set()}


def set_proms(username, proms):
    user = sync_user(MOCK_USERS[username])
    user.profile.custom_proms = proms
    user.profile.save()
    return user


@mock.patch("content.audiences.ldap_groups", return_value=GROUPS)
class AudienceTests(TestCase):
    def test_start_audiences_and_roles_exist(self, _):
        self.assertEqual(
            list(Audience.objects.values_list("key", "kind", "value")),
            [("224", "proms", "224"), ("225", "proms", "225"), ("226", "proms", "226"),
             ("cercle", "group", "team_cercle")],
        )
        self.assertEqual(
            set(PublishRole.objects.values_list("name", flat=True)),
            {"Bureau et admins", "Com int", "Zidents", "Groupe zt_cercle", "Groupe ViziO", "Groupe MT",
             "Groupe team_rezal", "Admins"},
        )
        comint = PublishRole.objects.get(name="Com int")
        self.assertEqual({(r.target, r.level) for r in comint.rights.all()},
                         {("all", Level.REVIEW), ("proms", Level.REVIEW), ("audience", Level.PUBLISH)})

    def test_rezal_publishes_for_proms_only(self, _):
        role = PublishRole.objects.get(name="Groupe team_rezal")
        self.assertEqual({r.audience.key for r in role.rights.all()}, {"224", "225", "226"})

    def test_me_lists_allowed_audiences(self, _):
        me = client_for("pg").get("/api/me").json()
        self.assertEqual([(a["key"], a["mode"]) for a in me["info_audiences"]],
                         [("224", "publish"), ("225", "publish"), ("226", "publish"), ("cercle", "publish")])
        self.assertTrue(me["can_post_info"])
        self.assertFalse(me["can_post_info_everyone"])
        self.assertIsNone(me["everyone_mode"])
        # zikfet (bureau) publie pour tout le monde et les prom's, pas pour le Cercle.
        me = client_for("zikfet").get("/api/me").json()
        self.assertEqual([a["key"] for a in me["info_audiences"]], ["224", "225", "226"])
        self.assertTrue(me["can_post_info_everyone"])
        self.assertEqual(me["everyone_mode"], "publish")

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
        self.assertEqual(r.json()["status"], "published")

    def test_others_cannot_target(self, _):
        c = client_for("zikfet")
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["225"]}, format="json").status_code, 201)
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 400)
        self.assertEqual(client_for("pg").post("/api/news", {"title": "x", "audiences": ["nope"]}, format="json").status_code, 400)
        r = c.post("/api/news", {"title": "x", "audiences": ["tous", "225"]}, format="json")
        self.assertEqual(r.status_code, 400)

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

    def test_members_role_publishes_to_their_group(self, _):
        c = client_for("zikfet")
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 400)
        role = PublishRole.objects.create(name="Membres", ldap_groups="team_cercle")
        RoleRight.objects.create(role=role, target="member", level=Level.PUBLISH)
        self.assertEqual(c.post("/api/news", {"title": "x", "audiences": ["cercle"]}, format="json").status_code, 201)

    def test_multipart_blank_means_everyone(self, _):
        c = client_for("comm")
        r = c.post("/api/news", {"title": "Tous", "audiences": ""}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["audiences"], [])
        self.assertFalse(r.json()["only_author"])
        r = client_for("pg").post("/api/news", {"title": "x", "audiences": ["224", "225"]}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([a["key"] for a in r.json()["audiences"]], ["224", "225"])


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
        self.assertEqual(r.json()["audiences"], [{"key": "elec", "label": "Elec", "kind": "group"}])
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


# --- Rôles de publication, propositions et validation (Rézal, 2026-12-16) ------------

ROLE_GROUPS = {"team_elec": {"pg", "zikfet"}, "com_int": {"comm"}, "team_cercle": set(), "zt_cercle": set()}


@mock.patch("content.audiences.ldap_groups", return_value=ROLE_GROUPS)
class ProposalTests(TestCase):
    """pg est Zt Elec (propose aux prom's et à tout le monde), comm est à Com int (valide),
    zikfet est membre de l'Elec et du bureau (publie pour tout le monde, ne valide pas)."""

    def setUp(self):
        self.elec = Audience.objects.create(key="elec", label="Elec", kind="group", value="team_elec",
                                            publisher_users="pg", order=40)
        set_proms("admin", "225")

    def titles(self, user, url="/api/news"):
        return [n["title"] for n in client_for(user).get(url).json()]

    def test_zt_publishes_for_his_association_directly(self, _):
        r = client_for("pg").post("/api/news", {"title": "Réu", "audiences": ["elec"]}, format="json")
        self.assertEqual(r.json()["status"], "published")
        self.assertEqual(self.titles("zikfet"), ["Réu"])

    def test_zt_proposes_to_a_proms_and_com_int_accepts(self, _):
        pg = client_for("pg")
        r = pg.post("/api/news", {"title": "Soirée Elec", "audiences": ["225"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        nid = r.json()["id"]
        self.assertEqual(r.json()["status"], "pending")
        self.assertEqual(r.json()["pending_for"], ["Prom's 225"])
        self.assertEqual(self.titles("admin"), [])  # 225, mais pas encore validée
        self.assertEqual(self.titles("pg"), [])  # pas dans le fil de l'auteur non plus…
        self.assertEqual(self.titles("pg", "/api/news?mine=1"), ["Soirée Elec"])  # … mais dans ses publications
        self.assertEqual(self.titles("zikfet", "/api/news?review=1"), [])  # bureau : ne valide pas
        self.assertEqual(client_for("zikfet").post(f"/api/news/{nid}/review", {"decision": "accept"},
                                                   format="json").status_code, 404)
        comm = client_for("comm")
        queue = comm.get("/api/news?review=1").json()
        self.assertEqual([n["title"] for n in queue], ["Soirée Elec"])
        self.assertTrue(queue[0]["can_review"])
        # bucque (sinon nom) de qui propose, puis l'association au nom de laquelle il le fait
        self.assertRegex(queue[0]["requested_by"], r"^\S.*, au nom de Elec$")
        self.assertEqual(client_for("comm").get("/api/me").json()["can_review"], True)
        self.assertEqual(pg.post(f"/api/news/{nid}/review", {"decision": "accept"}, format="json").status_code, 403)
        r = comm.post(f"/api/news/{nid}/review", {"decision": "accept"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["status"], "published")
        self.assertEqual(self.titles("admin"), ["Soirée Elec"])
        set_proms("comm", "225")  # déjà validée : plus rien à décider
        self.assertEqual(client_for("comm").post(f"/api/news/{nid}/review", {"decision": "accept"}, format="json").status_code, 400)

    def test_refused_then_resubmitted(self, _):
        pg = client_for("pg")
        nid = pg.post("/api/news", {"title": "Pub", "audiences": ["tous"]}, format="json").json()["id"]
        r = client_for("comm").post(f"/api/news/{nid}/review", {"decision": "refuse", "note": "Trop long"}, format="json")
        self.assertEqual(r.json()["status"], "refused")
        mine = pg.get("/api/news?mine=1").json()[0]
        self.assertEqual((mine["status"], mine["review_note"]), ("refused", "Trop long"))
        self.assertEqual(self.titles("comm", "/api/news?review=1"), [])
        r = pg.patch(f"/api/news/{nid}", {"body": "plus court"}, format="json")
        self.assertEqual(r.json()["status"], "pending")
        self.assertEqual(self.titles("comm", "/api/news?review=1"), ["Pub"])
        # retirer le canal à faire valider : publiée tout de suite, pour l'Elec seulement
        r = pg.patch(f"/api/news/{nid}", {"audiences": ["elec"]}, format="json")
        self.assertEqual(r.json()["status"], "published")

    def test_event_proposal_says_who_and_for_which_association(self, _):
        from accounts.models import Profile

        user = sync_user(MOCK_USERS["pg"])
        Profile.objects.update_or_create(user=user, defaults={"custom_bucque": "Hibou", "kfet_bucque": "", "bucque": ""})
        r = client_for("pg").post("/api/events", {"title": "Soirée", "start": "2030-01-10T20:00",
                                                    "audiences": ["225"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        queue = client_for("comm").get("/api/events?review=1").json()
        self.assertEqual(queue[0]["requested_by"], "Hibou, au nom de Elec")
        Profile.objects.filter(user=user).update(custom_bucque="")
        Profile.objects.filter(user=user).update(custom_bucque="", kfet_bucque="", bucque="")
        type(user).objects.filter(pk=user.pk).update(last_name="Dupont")
        self.assertEqual(client_for("comm").get("/api/events?review=1").json()[0]["requested_by"],
                         "Dupont, au nom de Elec")

    def test_mixed_channels_wait_for_the_proposed_one(self, _):
        role = PublishRole.objects.create(name="225", users="pg")
        RoleRight.objects.create(role=role, target="audience", audience=Audience.objects.get(key="225"), level=Level.PUBLISH)
        r = client_for("pg").post("/api/news", {"title": "Mix", "audiences": ["225", "226"]}, format="json")
        self.assertEqual((r.json()["status"], r.json()["pending_for"]), ("pending", ["Prom's 226"]))
        self.assertEqual(self.titles("zikfet"), [])  # même la 225 attend

    def test_proms_and_associations_do_not_mix(self, _):
        r = client_for("pg").post("/api/news", {"title": "Mix", "audiences": ["elec", "226"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("pas les deux", r.json()["audiences"][0])

    def test_everyone_publisher_and_reviewer_publish_directly(self, _):
        for u in ("zikfet", "comm"):
            r = client_for(u).post("/api/news", {"title": u, "audiences": ["tous"]}, format="json")
            self.assertEqual((r.status_code, r.json()["status"], r.json()["only_author"]), (201, "published", False))

    def test_resident_cannot_target_everyone(self, _):
        with mock.patch("content.audiences.ldap_groups", return_value={}):
            self.assertEqual(client_for("admin").post("/api/news", {"title": "x", "audiences": ["tous"]},
                                                      format="json").status_code, 201)  # bureau
        self.elec.publisher_users = ""
        self.elec.save()
        self.assertEqual(client_for("pg").post("/api/news", {"title": "x"}, format="json").status_code, 403)

    def test_com_int_moderates_public_infos_only(self, _):
        admin = sync_user(MOCK_USERS["admin"])
        public = News.objects.create(title="Pour tous", author=admin)
        elec = client_for("pg").post("/api/news", {"title": "Elec", "audiences": ["elec"]}, format="json").json()["id"]
        comm = client_for("comm")
        self.assertTrue(comm.get(f"/api/news/{public.id}").json()["can_edit"])
        self.assertEqual(client_for("zikfet").delete(f"/api/news/{public.id}").status_code, 403)
        self.assertEqual(comm.delete(f"/api/news/{public.id}").status_code, 204)
        self.assertEqual(comm.delete(f"/api/news/{elec}").status_code, 404)  # pas de l'Elec : ne la voit pas

    def test_precise_right_overrides_general_ones(self, _):
        bureau = PublishRole.objects.get(name="Bureau et admins")
        RoleRight.objects.create(role=bureau, target="audience", audience=Audience.objects.get(key="226"), level=Level.NONE)
        me = client_for("zikfet").get("/api/me").json()
        self.assertEqual([a["key"] for a in me["info_audiences"]], ["224", "225"])
        self.assertEqual(client_for("zikfet").post("/api/news", {"title": "x", "audiences": ["226"]},
                                                  format="json").status_code, 400)

    def test_event_proposal_hidden_from_agenda_until_accepted(self, _):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        r = client_for("pg").post("/api/events", {"title": "Tournoi", "start": start, "audiences": ["225"]}, format="json")
        self.assertEqual(r.json()["status"], "pending")
        eid = r.json()["id"]
        self.assertEqual(self.titles("admin", "/api/events"), [])
        self.assertIn(client_for("admin").get("/api/events/next").content, (b"", b"null"))
        self.assertEqual(self.titles("comm", "/api/events?review=1"), ["Tournoi"])
        client_for("comm").post(f"/api/events/{eid}/review", {"decision": "accept"}, format="json")
        self.assertEqual(self.titles("admin", "/api/events"), ["Tournoi"])

    def test_reviewers_for_notification(self, _):
        from accounts.backends import sync_user as su

        from .rights import reviewers

        pg = su(MOCK_USERS["pg"])
        n = News.objects.create(title="x", author=pg, status="pending")
        n.audiences.set([Audience.objects.get(key="225")])
        users = [su(MOCK_USERS[u]) for u in ("pg", "comm", "zikfet", "admin")]
        self.assertEqual([u.username for u in reviewers(n, users)], ["comm", "admin"])

    def test_my_rights_in_profile(self, _):
        me = client_for("pg").get("/api/me").json()
        self.assertEqual(me["role_sources"], [{"name": "Zidents", "why": "Zident de Elec"}])
        self.assertEqual(me["associations"], [{"key": "elec", "label": "Elec", "role": "Zident", "level": "review"}])
        self.assertEqual(me["everyone_mode"], "propose")
        self.assertEqual(me["channel_rights"][0], {"key": "tous", "label": "Tout le monde", "level": "propose",
                                                   "event_level": "propose", "by": "Zidents"})
        self.assertIn({"key": "225", "label": "Prom's 225", "kind": "proms", "mode": "propose"}, me["info_audiences"])
        self.assertEqual(client_for("comm").get("/api/me").json()["other_groups"], ["com_int"])
        member = client_for("zikfet").get("/api/me").json()["associations"]
        self.assertEqual(member, [{"key": "elec", "label": "Elec", "role": "Membre", "level": None}])

    def test_admin_check_page(self, _):
        from django.contrib.auth import get_user_model
        from django.test import Client

        sync_user(MOCK_USERS["pg"])
        boss = get_user_model().objects.create_superuser("boss", "", "x")
        c = Client()
        c.force_login(boss)
        r = c.get("/admin/content/publishrole/verifier/?login=pg")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Zidents")
        self.assertContains(r, "Prom&#x27;s 225")
        self.assertEqual(c.get("/admin/content/publishrole/").status_code, 200)
        self.assertEqual(c.get(f"/admin/content/publishrole/{PublishRole.objects.first().pk}/change/").status_code, 200)
        self.assertEqual(c.get(f"/admin/content/audience/{self.elec.pk}/change/").status_code, 200)
