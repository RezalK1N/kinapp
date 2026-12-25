from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.providers.base import Identity


class MockLoginTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

    def _csrf(self):
        self.client.get("/api/auth/csrf")
        return self.client.cookies["csrftoken"].value

    def test_login_ok_and_me(self):
        token = self._csrf()
        r = self.client.post("/api/auth/login", {"username": "comm", "password": "kinapp"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["can_publish"])
        me = self.client.get("/api/me").json()
        self.assertEqual(me["bucque"], "Kom'")
        self.assertFalse(me["is_admin"] or me["can_access_admin"])  # comm n'est pas admin
        self.assertIn("resident", me["roles"])

    def test_shared_post_session_is_short(self):
        post = lambda **kw: self.client.post(  # noqa: E731
            "/api/auth/login", {"username": "pg", "password": "kinapp", **kw}, format="json", HTTP_X_CSRFTOKEN=self._csrf())
        self.assertEqual(post(poste=True).status_code, 200)
        self.assertEqual(self.client.session.get_expiry_age(), 12 * 3600)
        self.client.logout()
        self.assertEqual(post().status_code, 200)
        self.assertGreater(self.client.session.get_expiry_age(), 40 * 86400)

    def test_login_bad_password(self):
        token = self._csrf()
        r = self.client.post("/api/auth/login", {"username": "pg", "password": "x"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 400)

    @override_settings(KINAPP_LOGIN_MAX_FAILURES=3)
    def test_compte_verrouille_apres_echecs(self):
        token = self._csrf()
        post = lambda pw, u="pg": self.client.post(  # noqa: E731
            "/api/auth/login", {"username": u, "password": pw}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual([post("x").status_code for _ in range(3)], [400, 400, 400])
        r = post("kinapp")  # bon mot de passe, mais compte verrouillé
        self.assertEqual(r.status_code, 429)
        self.assertIn("Trop d'essais", r.json()["detail"])
        self.assertEqual(post("kinapp", "PG").status_code, 429)  # même compte, casse différente
        self.assertEqual(post("kinapp", "comm").status_code, 200)  # les autres comptes ne sont pas touchés

    def test_succes_remet_le_compteur_a_zero(self):
        post = lambda pw: self.client.post(  # noqa: E731
            "/api/auth/login", {"username": "pg", "password": pw}, format="json", HTTP_X_CSRFTOKEN=self._csrf())
        with override_settings(KINAPP_LOGIN_MAX_FAILURES=2):
            post("x")
            self.assertEqual(post("kinapp").status_code, 200)
            post("x")
            self.assertEqual(post("kinapp").status_code, 200)

    def test_pas_gadz_ni_conscrit_message_dedie(self):
        token = self._csrf()
        r = self.client.post("/api/auth/login", {"username": "nongadz", "password": "kinapp"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 403)
        self.assertIn("pas enregistré gadzarts", r.json()["detail"])
        self.assertEqual(self.client.get("/api/me").status_code, 403)
        from django.contrib.auth import get_user_model

        self.assertFalse(get_user_model().objects.filter(username="nongadz").exists())  # aucun compte local créé
        r = self.client.post("/api/auth/login", {"username": "nongadz", "password": "x"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.json()["detail"], "Identifiant ou mot de passe incorrect.")  # mauvais mot de passe : rien ne fuit

    def test_login_requires_csrf(self):
        r = self.client.post("/api/auth/login", {"username": "pg", "password": "kinapp"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_me_requires_login(self):
        self.assertEqual(self.client.get("/api/me").status_code, 403)


@override_settings(KINAPP_AUTH_MODE="niki")
class NikiProviderTests(TestCase):
    def test_roles_refreshed_at_each_login(self):
        from accounts.backends import KinappBackend

        identity = Identity("jdupont", "Jean", "Dupont", bucque="Zgeg 42", roles=["comm"])
        with mock.patch("accounts.providers.niki.NikiProvider.authenticate", return_value=identity):
            user = KinappBackend().authenticate(None, username="jdupont", password="secret")
        self.assertEqual(user.profile.roles, ["comm"])
        self.assertFalse(user.has_usable_password())

        identity.roles = []
        with mock.patch("accounts.providers.niki.NikiProvider.authenticate", return_value=identity):
            user = KinappBackend().authenticate(None, username="jdupont", password="secret")
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.roles, [])

    @override_settings(NIKI={"METHOD": "http", "LOGIN_URL": "https://niki.test/api/check", "API_TOKEN": "t", "TIMEOUT": 1})
    def test_http_method(self):
        from accounts.providers.niki import NikiProvider

        directory = mock.Mock()
        directory.lookup.return_value = {"roles": ["admin"], "bucque": "Rézal", "fams": "23", "proms": "223"}
        ok = mock.Mock(status_code=200, json=lambda: {"first_name": "Alex"})
        with mock.patch("accounts.providers.niki.requests.post", return_value=ok) as post:
            ident = NikiProvider(directory).authenticate("alex", "pw")
        self.assertEqual(ident.roles, ["admin"])
        self.assertEqual(ident.first_name, "Alex")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer t")

        with mock.patch("accounts.providers.niki.requests.post", return_value=mock.Mock(status_code=401)):
            self.assertIsNone(NikiProvider(directory).authenticate("alex", "bad"))


class NikiDbMethodTests(TestCase):
    """Simule le schéma de niki (auth_user + appuser_utilisateur) dans la base de test."""

    def setUp(self):
        from django.contrib.auth.hashers import make_password
        from django.db import connection

        h = make_password("secret")
        with connection.cursor() as cur:
            cur.execute(
                "CREATE TABLE niki_user (id integer, username varchar(150), password varchar(128),"
                " first_name varchar(150), last_name varchar(150), email varchar(254), is_active bool)"
            )
            cur.execute(
                "CREATE TABLE niki_utilisateur (user_ptr_id integer, bucque varchar(50), fams varchar(10),"
                " proms varchar(10), phone varchar(20), is_gadz bool, is_conscrit bool)"
            )
            cur.execute(
                "INSERT INTO niki_user VALUES (1, 'jdupont', %s, 'Jean', 'Dupont', 'j@x.fr', %s),"
                " (2, 'parti', %s, '', '', '', %s), (3, 'sansfiche', %s, '', '', '', %s),"
                " (4, 'expire', %s, '', '', '', %s)",
                [h, True, h, False, h, True, h, True],
            )
            cur.execute(
                "INSERT INTO niki_utilisateur VALUES (1, 'Zgeg 42', '46', '224', '0611223344', %s, %s),"
                " (4, 'Vieux', '77', '210', '', %s, %s)",
                [True, False, False, False],
            )
        from django.core.cache import cache

        cache.clear()

    def provider(self, **overrides):
        from django.conf import settings

        from accounts.providers.niki import NikiProvider

        conf = dict(settings.NIKI, DB_TABLE="niki_user", DB_PROFILE_TABLE="niki_utilisateur", **overrides)
        directory = mock.Mock()
        directory.lookup.return_value = {"roles": ["comm"], "bucque": "ldap", "fams": "", "proms": ""}
        with override_settings(NIKI=conf):
            return NikiProvider(directory, db_alias="default")

    def test_db_method_reads_niki_profile(self):
        p = self.provider()
        ident = p.authenticate("jdupont", "secret")
        self.assertEqual((ident.first_name, ident.bucque, ident.fams, ident.proms), ("Jean", "Zgeg 42", "46", "224"))
        self.assertEqual(ident.phone, "0611223344")
        self.assertEqual(ident.roles, ["comm"])
        self.assertIsNone(p.authenticate("jdupont", "faux"))
        self.assertIsNone(p.authenticate("inconnu", "secret"))
        self.assertIsNone(p.authenticate("parti", "secret"))  # is_active = false

    def test_non_standard_hash_refused(self):
        from django.db import connection

        for weird in ["md5$abc", "!unusable", "secret", ""]:
            with connection.cursor() as cur:
                cur.execute("UPDATE niki_user SET password = %s WHERE username = 'sansfiche'", [weird])
            self.assertIsNone(self.provider().authenticate("sansfiche", "secret"), weird)

    def test_missing_profile_falls_back_to_ldap(self):
        self.assertEqual(self.provider().authenticate("sansfiche", "secret").bucque, "ldap")

    def test_cases_gadz_conscrit(self):
        from django.db import connection

        p = self.provider()
        self.assertTrue(p.authenticate("jdupont", "secret").registered)
        self.assertFalse(p.authenticate("expire", "secret").registered)  # ni gadz ni conscrit
        self.assertFalse(p.authenticate("sansfiche", "secret").registered)  # pas de fiche niki
        with connection.cursor() as cur:
            cur.execute("UPDATE niki_utilisateur SET is_conscrit = %s WHERE user_ptr_id = 4", [True])
        self.assertTrue(p.authenticate("expire", "secret").registered)
        with mock.patch("accounts.backends.get_provider", return_value=p), self.assertRaises(Exception) as ctx:
            from accounts.backends import KinappBackend

            with connection.cursor() as cur:
                cur.execute("UPDATE niki_utilisateur SET is_conscrit = %s", [False])
            KinappBackend().authenticate(None, "expire", "secret")
        self.assertEqual(type(ctx.exception).__name__, "NotRegistered")

    def test_colonnes_illisibles_filtre_desactive(self):
        from django.core.cache import cache

        cache.clear()
        ident = self.provider(DB_COL_IS_GADZ="pas_de_droit", DB_COL_IS_CONSCRIT="").authenticate("expire", "secret")
        self.assertIsNone(ident.registered)  # le login marche comme avant


class AnnuaireTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    def test_requires_login(self):
        self.assertEqual(APIClient().get("/api/annuaire").status_code, 403)

    def test_mock_list_sorted(self):
        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        c = APIClient()
        c.force_authenticate(sync_user(MOCK_USERS["pg"]))
        c.post("/api/me/accept-terms")
        data = c.get("/api/annuaire").json()
        names = [e["name"] for e in data]
        self.assertEqual(names, sorted(names, key=str.casefold))
        self.assertTrue(all("chambre" in e and "phone" in e for e in data))

    def test_niki_query(self):
        from django.conf import settings
        from django.db import connection

        from accounts import directory

        with connection.cursor() as cur:
            cur.execute("CREATE TABLE nu (id integer, username varchar(150), first_name varchar(150), last_name varchar(150), email varchar(254), is_active bool)")
            cur.execute("CREATE TABLE np (user_ptr_id integer, bucque varchar(50), fams varchar(10), proms varchar(10), chambre varchar(10), phone varchar(20), is_gadz bool, is_conscrit bool)")
            cur.execute("INSERT INTO nu VALUES (1, 'a', 'Jean', 'D', '', %s), (2, 'b', '', '', '', %s), (3, 'c', '', '', '', %s), (4, 'd', '', '', '', %s)", [True, False, True, True])
            cur.execute("INSERT INTO np VALUES (1, 'Zgeg', '46', '224', '177', '0600', %s, %s), (2, 'Parti', '', '', '', '', %s, %s),"
                        " (3, NULL, '77', '225', '146', '', %s, %s), (4, 'Ext', '', '226', '1', '', %s, NULL)",
                        [True, False, True, True, False, True, False])
            cur.execute("UPDATE nu SET first_name = 'Léa', last_name = 'M' WHERE id = 3")
        conf = dict(settings.NIKI, DB_TABLE="nu", DB_PROFILE_TABLE="np")
        fake = mock.MagicMock()
        fake.databases = {"niki": {}}
        fake.__getitem__.return_value = connection
        from django.core.cache import cache

        cache.clear()
        with override_settings(NIKI=conf), mock.patch("accounts.directory.connections", fake), \
                mock.patch("accounts.gadz.connections", fake):
            rows = directory._niki_entries()
        rows = sorted((directory._with_name(r) for r in rows), key=lambda r: r["name"])
        self.assertEqual([(r["name"], r["chambre"]) for r in rows], [("Léa M", "146"), ("Zgeg", "177")])


class ArchisTests(TestCase):
    def test_proms_parsing(self):
        from accounts.directory import is_archi

        for p in ["223", "217", "Bo223", "LI 219", ".23", "2022", "223/224", "Hors prom's 218"]:
            self.assertTrue(is_archi(p), p)
        for p in ["224", "225", "226", "Cl224", ".24", "2025", "225/226", "", "?", "PG"]:
            self.assertFalse(is_archi(p), p)
        with override_settings(KINAPP_DIRECTORY_ARCHI_MAX_PROMS=0):
            self.assertFalse(is_archi("217"))

    def test_annuaire_hides_archis(self):
        from django.core.cache import cache

        from accounts import directory

        cache.delete(directory.CACHE_KEY)
        rows = [dict(username=u, bucque=u, fams="", proms=p, first_name="", last_name="", chambre="", phone="")
                for u, p in [("vieux", "223"), ("jeune", "224"), ("vide", "")]]
        with mock.patch("accounts.directory._mock_entries", return_value=rows):
            names = [e["username"] for e in directory.entries()]
        self.assertEqual(sorted(names), ["jeune", "vide"])
        cache.delete(directory.CACHE_KEY)


class HidePhoneTests(TestCase):
    def test_hide_phone(self):
        from django.core.cache import cache

        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        cache.clear()
        c = APIClient()
        c.force_authenticate(sync_user(MOCK_USERS["pg"]))
        c.post("/api/me/accept-terms")
        r = c.patch("/api/me", {"hide_phone": True}, format="json")
        self.assertTrue(r.json()["hide_phone"])
        mine = next(e for e in c.get("/api/annuaire").json() if e["username"] == "pg")
        self.assertEqual(mine["phone"], "")
        other = next(e for e in c.get("/api/annuaire").json() if e["username"] == "comm")
        self.assertNotEqual(other["phone"], "")


class SelfEditTests(TestCase):
    def test_kgibs_and_bucque_override_niki(self):
        from django.core.cache import cache

        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        cache.clear()
        user = sync_user(MOCK_USERS["pg"])
        c = APIClient()
        c.force_authenticate(user)
        c.post("/api/me/accept-terms")
        r = c.patch("/api/me", {"kgibs": " 4-77 ", "custom_bucque": "Zgeg"}, format="json")
        self.assertEqual((r.json()["kgibs"], r.json()["bucque"], r.json()["niki_bucque"]), ("4-77", "Zgeg", "Zgeg 42"))
        mine = next(e for e in c.get("/api/annuaire").json() if e["username"] == "pg")
        self.assertEqual((mine["chambre"], mine["name"]), ("4-77", "Zgeg"))
        # Une reconnexion (resync niki) ne doit pas écraser les saisies.
        sync_user(MOCK_USERS["pg"])
        self.assertEqual(c.get("/api/me").json()["kgibs"], "4-77")
        self.assertEqual(c.patch("/api/me", {"kgibs": "x" * 21}, format="json").status_code, 400)


class LdapDirectoryTests(TestCase):
    def test_roles_from_groups_case_insensitive_and_anonymous_bind(self):
        from accounts.providers import ldap as L

        conf = {
            "URI": "ldap://ldap.test", "BIND_DN": "", "BIND_PASSWORD": "", "USER_BASE": "ou=users,dc=rezal,dc=fr",
            "USER_FILTER": "(cn={username})", "GROUP_BASE": "ou=groups,dc=rezal,dc=fr", "GROUP_FILTER": "(member={dn})",
            "GROUP_ROLE_MAP": {"team_rezal": "admin", "vizio": "zio|comm"}, "ATTR_BUCQUE": "", "ATTR_FAMS": "", "ATTR_PROMS": "",
        }
        user = mock.MagicMock(entry_dn="cn=jdupont,ou=users,dc=rezal,dc=fr")
        user.__contains__.return_value = False
        groups = []
        for cn in ["team_rezal", "ViziO", "TVkin"]:
            g = mock.MagicMock()
            g.__contains__.return_value = True
            g.cn.value = cn
            groups.append(g)
        conn = mock.MagicMock()
        conn.__enter__.return_value = conn
        searches = []

        def search(base, flt, *a, **k):
            searches.append(flt)
            conn.entries = [user] if len(searches) == 1 else groups

        conn.search.side_effect = search
        with mock.patch.object(L, "Connection", return_value=conn) as C, mock.patch.object(L, "Server"):
            info = L.LdapDirectory(conf).lookup("jdupont")
        self.assertEqual(info["roles"], ["admin", "comm", "zio"])
        self.assertEqual(searches[0], "(cn=jdupont)")
        self.assertEqual(searches[1], "(member=cn=jdupont,ou=users,dc=rezal,dc=fr)")
        self.assertIsNone(C.call_args.kwargs["user"])  # bind anonyme


class DefaultRoleMapTests(TestCase):
    def test_default_mapping(self):
        from django.conf import settings

        m = {k.lower(): v for k, v in settings.LDAP["GROUP_ROLE_MAP"].items()}
        self.assertEqual(m["team_rezal"], "admin|rezal")
        self.assertEqual(m["com_int"], "comm")
        self.assertEqual(m["team_kfet"], "zikfet")
        self.assertEqual(m["zt_cercle"], "zio")
        self.assertNotIn("zio", m)

    def test_zio_is_admin_and_multi_roles(self):
        from accounts import roles as R
        from accounts.backends import sync_user
        from accounts.providers.base import Identity

        user = sync_user(Identity("cercle", roles=["zio"]))
        self.assertTrue(R.is_admin(user) and R.can_publish(user) and user.is_staff)


class FamsPromsTests(TestCase):
    def test_constrained_values(self):
        from django.core.cache import cache

        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS
        from accounts.views import proms_choices

        cache.clear()
        c = APIClient()
        c.force_authenticate(sync_user(MOCK_USERS["pg"]))
        c.post("/api/me/accept-terms")
        choices = c.get("/api/me").json()["proms_choices"]
        self.assertEqual(choices, proms_choices())
        self.assertTrue(all(len(p) == 3 and p.startswith("2") for p in choices))
        for bad in [{"custom_proms": "999"}, {"custom_proms": "abc"}, {"custom_fams": "12\n3"}, {"custom_fams": "x"*21}]:
            self.assertEqual(c.patch("/api/me", bad, format="json").status_code, 400, bad)
        for ok in ["XLVI-77", "129μ16", "46 bis", "<b>7</b>"]:
            self.assertEqual(c.patch("/api/me", {"custom_fams": ok}, format="json").json()["fams"], ok)
        r = c.patch("/api/me", {"custom_proms": choices[1], "custom_fams": "77"}, format="json").json()
        self.assertEqual((r["proms"], r["fams"], r["niki_fams"]), (choices[1], "77", "46"))
        mine = next(e for e in c.get("/api/annuaire").json() if e["username"] == "pg")
        self.assertEqual((mine["proms"], mine["fams"]), (choices[1], "77"))
        # Vider = revenir à la valeur de niki
        self.assertEqual(c.patch("/api/me", {"custom_fams": ""}, format="json").json()["fams"], "46")


class PrivacyTests(TestCase):
    """Règles d'usage, coordonnées légales, suppression du profil Kinapp."""

    def setUp(self):
        from django.core.cache import cache

        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        cache.clear()
        self.user = sync_user(MOCK_USERS["pg"])
        self.c = APIClient()
        self.c.force_authenticate(self.user)

    def test_terms_gate_annuaire(self):
        self.assertFalse(self.c.get("/api/me").json()["terms_accepted"])
        self.assertEqual(self.c.get("/api/annuaire").status_code, 403)
        self.assertTrue(self.c.post("/api/me/accept-terms").json()["terms_accepted"])
        self.assertEqual(self.c.get("/api/annuaire").status_code, 200)
        # Une reconnexion (resync niki) garde l'acceptation ; une nouvelle version la redemande.
        from accounts.backends import sync_user
        from accounts.providers.mock import MOCK_USERS

        sync_user(MOCK_USERS["pg"])
        self.assertTrue(self.c.get("/api/me").json()["terms_accepted"])
        from django.conf import settings

        with override_settings(KINAPP_LEGAL=dict(settings.KINAPP_LEGAL, TERMS_VERSION="v2")):
            self.assertFalse(self.c.get("/api/me").json()["terms_accepted"])

    def test_legal_public(self):
        legal = {"ORG_NAME": "Asso exemple", "CONTACT_EMAIL": "bureau@example.org"}
        kfet = {"SEARCH_SHOW_BALANCE": False, "OTHERS_PAGE_ROLES": ["kfet"]}
        with override_settings(KINAPP_LEGAL=legal, KFET=kfet):
            r = APIClient().get("/api/legal")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"org_name": "Asso exemple", "contact_email": "bureau@example.org",
                                    "kfet_balance_public": False, "kfet_history_public": False})

    def test_delete_me(self):
        from django.contrib.auth import get_user_model

        from accounts.models import Profile
        from content.models import News
        from recharge.models import RechargeRequest

        self.c.patch("/api/me", {"hide_phone": True, "kgibs": "146"}, format="json")
        news = News.objects.create(title="t", body="b", author=self.user)
        r = RechargeRequest.objects.create(user=self.user, kfet_user_id=1, amount_cents=1000)
        self.assertEqual(self.c.post("/api/me/delete", {}, format="json").status_code, 400)
        self.assertEqual(self.c.post("/api/me/delete", {"confirm": True}, format="json").status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="pg").exists())
        self.assertFalse(Profile.objects.filter(kgibs="146").exists())
        news.refresh_from_db()
        r.refresh_from_db()
        self.assertIsNone(news.author)
        self.assertIsNone(r.user)

    def test_delete_me_kills_sessions(self):
        from django.contrib.auth import get_user_model
        from django.test import Client

        c1, c2 = Client(), Client()
        for c in (c1, c2):
            c.post("/api/auth/login", {"username": "pg", "password": "kinapp"}, content_type="application/json")
        self.assertEqual(c2.get("/api/me").status_code, 200)
        self.assertEqual(c1.post("/api/me/delete", {"confirm": True}, content_type="application/json").status_code, 200)
        self.assertEqual(c2.get("/api/me").status_code, 403)
        self.assertFalse(get_user_model().objects.filter(username="pg").exists())

    def test_purge_profils(self):
        from datetime import timedelta
        from io import StringIO

        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.utils import timezone

        User = get_user_model()
        User.objects.filter(pk=self.user.pk).update(last_login=timezone.now() - timedelta(days=400))
        User.objects.create(username="recent", last_login=timezone.now())
        User.objects.create_superuser("root", password="x", last_login=timezone.now() - timedelta(days=999))
        out = StringIO()
        call_command("purge_profils", "--dry-run", stdout=out)
        self.assertIn("1 profil", out.getvalue())
        self.assertTrue(User.objects.filter(username="pg").exists())
        call_command("purge_profils", stdout=StringIO())
        self.assertEqual(sorted(User.objects.values_list("username", flat=True)), ["recent", "root"])


class AdminGroupsTests(TestCase):
    def test_role_rezal_donne_les_droits_photos(self):
        from accounts.backends import sync_user

        u = sync_user(Identity(username="r", roles=["admin", "rezal"]))
        self.assertTrue(u.is_staff)
        self.assertTrue(u.has_perm("photos.change_album"))
        self.assertTrue(u.has_perm("photos.view_removalrequest"))
        self.assertFalse(u.has_perm("content.change_event"))
        # Sorti de team_rezal dans le LDAP : droits retirés à la connexion suivante.
        from django.contrib.auth import get_user_model

        u = sync_user(Identity(username="r", roles=["admin"]))
        u = get_user_model().objects.get(pk=u.pk)
        self.assertFalse(u.has_perm("photos.change_album"))
