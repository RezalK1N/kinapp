from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.backends import sync_user
from accounts.models import Profile
from accounts.providers.base import Identity

from . import lise

PARIS = ZoneInfo("Europe/Paris")
LISE_ID = "2024-4677"

# Flux fictif, même forme que l'iCal de Lise (champs repris de better-lise).
ICS = """BEGIN:VCALENDAR\r
VERSION:2.0\r
PRODID:-//Lise//FR\r
BEGIN:VEVENT\r
UID:cours-1@lise\r
DTSTART;TZID=Europe/Paris:20261207T080000\r
DTEND;TZID=Europe/Paris:20261207T100000\r
SUMMARY:Mecanique des fluides\r
LOCATION:Amphi 46\r
DESCRIPTION:- MODULES : MECA_FLUIDES\\n- TYPE_ACTIVITE : CM\\n- GROUPES : 2A\r
  KIN\\n- INTERVENANTS : DUPONT Jean\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:cours-2@lise\r
DTSTART:20261208T130000Z\r
DTEND:20261208T150000Z\r
SUMMARY:ED Thermique\r
LOCATION:Salle 77\r
DESCRIPTION:- TYPE_ACTIVITE : ED_TD\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:annule@lise\r
STATUS:CANCELLED\r
DTSTART:20261209T080000\r
SUMMARY:Cours annulé\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:casse@lise\r
DTSTART:pas-une-date\r
SUMMARY:Illisible\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:loin@lise\r
DTSTART:20290101T080000\r
SUMMARY:Trop loin\r
END:VEVENT\r
END:VCALENDAR\r
"""

NOW = datetime(2026, 12, 5, 13, 0, tzinfo=PARIS)


def resp(body: str, code=200, ctype="text/calendar; charset=utf-8"):
    r = requests.Response()
    r.status_code = code
    r._content = body.encode("utf-8")
    r.headers["Content-Type"] = ctype
    r.encoding = "utf-8" if "charset" in ctype else None
    return r


class ParseTests(TestCase):
    def test_cours_lus(self):
        events = lise.parse(ICS)
        self.assertEqual(len(events), 3)  # annulé et illisible écartés
        cm, ed = events[0], events[1]
        self.assertEqual(cm["title"], "Meca fluides")
        self.assertEqual(cm["kind"], "CM")
        self.assertEqual(cm["kind_class"], "cm")
        self.assertEqual(cm["location"], "Amphi 46")
        self.assertEqual(cm["source"], "ecole")
        self.assertFalse(cm["can_edit"])
        # Ligne repliée (« 2A » + « KIN », une espace gardée) et texte du titre gardé dans la description.
        self.assertEqual(cm["description"], "Mecanique des fluides · CM · Groupe 2A KIN · DUPONT Jean")
        self.assertEqual(datetime.fromisoformat(cm["start"]), datetime(2026, 12, 7, 8, 0, tzinfo=PARIS))
        self.assertEqual((ed["kind"], ed["kind_class"]), ("ED", "ed"))
        self.assertEqual(ed["title"], "ED Thermique")
        self.assertEqual(datetime.fromisoformat(ed["start"]), datetime(2026, 12, 8, 14, 0, tzinfo=PARIS))
        self.assertTrue(cm["id"].startswith("lise-"))
        self.assertNotEqual(cm["id"], ed["id"])

    @override_settings(LISE={**settings.LISE, "Z_IS_LOCAL": True})
    def test_z_heure_locale(self):
        ed = lise.parse(ICS)[1]
        self.assertEqual(datetime.fromisoformat(ed["start"]), datetime(2026, 12, 8, 13, 0, tzinfo=PARIS))

    def test_pas_un_calendrier(self):
        with self.assertRaises(ValueError):
            lise.parse("<html>Maintenance</html>")

    def test_type_devine_depuis_le_titre(self):
        ics = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20261207T080000\nSUMMARY:CM Maths\nEND:VEVENT\nEND:VCALENDAR"
        self.assertEqual(lise.parse(ics)[0]["kind_class"], "cm")

    def test_flux_reel_description_et_renommage(self):
        # Forme exacte d'un vrai flux Lise (2026-12-06) : titre en codes, champ DESCRIPTION.
        ics = (
            "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20261207T080000\nDTEND:20261207T100000\n"
            "SUMMARY:FITE_S7_GIPA_AI_2627 (ED_TD) FITE_S7_GIM2_ED3_AI_2627\\n\n"
            "DESCRIPTION:- TYPE_ACTIVITE : ED_TD\\n- MODULES : UEI Organiser-Excellence Opérationnelle\\n"
            "- GROUPES : 7GIM2-3\\n- INTERVENANTS : DUPONT Jean\\n- DESCRIPTION : Maitrise des processus"
            "      Les tiers-temps commencent à 8H40\\n\n"
            "END:VEVENT\nBEGIN:VEVENT\nDTSTART:20261208T080000\n"
            "SUMMARY: (MANIF) FITE_AI_1_2627\\n\n"
            "DESCRIPTION:- TYPE_ACTIVITE : INDISP\\n- MODULES : \\n- GROUPES : PGE\\n- INTERVENANTS :  \\n"
            "- DESCRIPTION : VACANCES\\n\n"
            "END:VEVENT\nBEGIN:VEVENT\nDTSTART:20261209T080000\n"
            "DESCRIPTION:- TYPE_ACTIVITE : TPS\\n- MODULES : UEF Mécanique des Solides\\n- DESCRIPTION : \\n\n"
            "END:VEVENT\nEND:VCALENDAR"
        )
        gipa, vacances, tp = lise.parse(ics)
        self.assertEqual(gipa["title"], "GIPA")
        self.assertEqual(
            gipa["description"],
            "Maitrise des processus\nLes tiers-temps commencent à 8H40\nED · Groupe 7GIM2-3 · DUPONT Jean",
        )
        # Module vide : le champ GROUPES n'est pas pris pour le module, le texte libre sert de titre.
        self.assertEqual(vacances["title"], "Vacances")
        self.assertEqual(vacances["description"], "Indisponible · Groupe PGE")
        self.assertEqual((tp["title"], tp["kind_class"]), ("UEF Mécanique des Solides", "tp"))

    def test_mot_test_en_controle(self):
        ics = (
            "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20261207T080000\nSUMMARY:x\n"
            "DESCRIPTION:- TYPE_ACTIVITE : ED_TD\\n- MODULES : Anglais\\n- DESCRIPTION : Test de mi-semestre\\n\n"
            "END:VEVENT\nBEGIN:VEVENT\nDTSTART:20261208T080000\nSUMMARY:x\n"
            "DESCRIPTION:- TYPE_ACTIVITE : TEST_OH\\n- MODULES : Méca\\n\n"
            "END:VEVENT\nBEGIN:VEVENT\nDTSTART:20261209T080000\nSUMMARY:x\n"
            "DESCRIPTION:- TYPE_ACTIVITE : ED_TD\\n- MODULES : Protestantisme et industrie\\n\n"
            "END:VEVENT\nEND:VCALENDAR"
        )
        self.assertEqual([e["kind_class"] for e in lise.parse(ics)], ["exam", "exam", "ed"])

    def test_renommage(self):
        self.assertEqual(lise.rename_module("UEI Organiser excellence opérationnelle"), "GIPA")
        self.assertEqual(lise.rename_module("UEI Réaliser-Produit"), "UEI Réaliser-Produit")

    def test_empreinte(self):
        self.assertTrue(lise.valid_id("2024-1234"))
        for bad in ["", "2024-123", "20241234", "2024-1234/../x", "abcd-efgh"]:
            self.assertFalse(lise.valid_id(bad))
        self.assertNotIn("2024", lise.fingerprint("2024-1234"))
        self.assertNotEqual(lise.fingerprint("2024-1234"), lise.fingerprint("2024-1235"))


@mock.patch("ecole.lise.timezone.now", return_value=NOW)
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = sync_user(Identity(username="zgeg", bucque="Zgeg"))
        self.client.force_authenticate(self.user)

    def set_id(self, value=LISE_ID):
        return self.client.patch("/api/me", {"lise_id": value}, format="json")

    def week(self):
        return self.client.get("/api/edt?from=2026-12-07&to=2026-12-13")

    def test_connexion_requise(self, _now):
        self.assertIn(APIClient().get("/api/edt?from=2026-12-07&to=2026-12-13").status_code, (401, 403))

    @mock.patch("ecole.lise.requests.get")
    def test_sans_identifiant(self, get, _now):
        r = self.week()
        self.assertEqual((r.status_code, r.data["available"], r.data["reason"]), (200, False, "no_id"))
        get.assert_not_called()

    def test_identifiant_valide_et_garde(self, _now):
        self.assertEqual(self.set_id("12-34").status_code, 400)
        r = self.set_id(" 2024-4677 ")
        self.assertEqual((r.status_code, r.data["lise_id"]), (200, LISE_ID))
        # Enregistré une fois pour toutes dans le profil Kinapp.
        self.assertEqual(Profile.objects.get(user=self.user).lise_id, LISE_ID)
        self.assertEqual(self.client.get("/api/me").data["lise_id"], LISE_ID)
        self.assertEqual(self.set_id("").data["lise_id"], "")

    @mock.patch("ecole.lise.requests.get")
    def test_cours_de_la_semaine_et_cache(self, get, _now):
        get.return_value = resp(ICS)
        self.set_id()
        for _ in range(3):
            r = self.week()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["available"])
        self.assertFalse(r.data["stale"])
        self.assertTrue(r.data["has_courses"])
        self.assertEqual([e["kind_class"] for e in r.data["events"]], ["cm", "ed"])
        self.assertEqual(get.call_count, 1)  # Lise lue une fois par heure au plus
        url = get.call_args.args[0]
        self.assertEqual(url, f"https://lise.ensam.eu/ical_apprenant/{LISE_ID}")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        # Semaine sans cours : rien, mais le flux en contient.
        r = self.client.get("/api/edt?from=2026-12-14&to=2026-12-20")
        self.assertEqual((r.data["events"], r.data["has_courses"]), ([], True))
        # Hors fenêtre gardée en mémoire (2029) : écarté.
        self.assertEqual(len(cache.get(f"lise:{lise.fingerprint(LISE_ID)}")["events"]), 2)

    @mock.patch("ecole.lise.requests.get")
    def test_actualiser_relit_lise_une_fois_par_minute(self, get, _now):
        get.return_value = resp(ICS)
        self.set_id()
        self.week()
        self.client.get("/api/edt?from=2026-12-07&to=2026-12-13&refresh=1")
        self.assertEqual(get.call_count, 1)  # lu il y a moins d'une minute
        later = NOW + timedelta(minutes=2)
        with mock.patch("ecole.lise.timezone.now", return_value=later):
            self.client.get("/api/edt?from=2026-12-07&to=2026-12-13&refresh=1")
            self.client.get("/api/edt?from=2026-12-07&to=2026-12-13&refresh=1")
        self.assertEqual(get.call_count, 2)

    @mock.patch("ecole.lise.requests.get")
    def test_lise_en_panne_copie_de_secours(self, get, _now):
        get.return_value = resp(ICS)
        self.set_id()
        self.week()
        get.reset_mock()
        get.side_effect = requests.ConnectionError(f"https://lise.ensam.eu/ical_apprenant/{LISE_ID} refusé")
        later = NOW.replace(hour=15)
        with mock.patch("ecole.lise.timezone.now", return_value=later), self.assertLogs("ecole.lise", "WARNING") as logs:
            r = self.week()
            r2 = self.week()
        self.assertEqual((r.data["available"], r.data["stale"], r.data["reason"]), (True, True, "unreachable"))
        self.assertEqual(len(r.data["events"]), 2)
        self.assertEqual(r2.data["stale"], True)
        self.assertEqual(get.call_count, 1)  # pas de nouvel essai avant LISE_RETRY
        # L'identifiant n'apparaît jamais dans les journaux.
        self.assertNotIn(LISE_ID, "\n".join(logs.output))
        self.assertIn("ConnectionError", "\n".join(logs.output))

    @mock.patch("ecole.lise.requests.get")
    def test_lise_en_panne_sans_copie(self, get, _now):
        self.set_id()
        for page in [resp("oups", 502), resp("<html>Maintenance</html>", ctype="text/html"),
                     requests.Timeout("trop long")]:
            cache.clear()
            get.side_effect = page if isinstance(page, Exception) else None
            get.return_value = page
            r = self.week()
            self.assertEqual((r.status_code, r.data["available"], r.data["reason"]), (200, False, "unreachable"))

    @override_settings(LISE={**settings.LISE, "ICAL_URL": ""})
    @mock.patch("ecole.lise.requests.get")
    def test_non_configure(self, get, _now):
        self.set_id()
        r = self.week()
        self.assertEqual((r.data["available"], r.data["reason"]), (False, "not_configured"))
        get.assert_not_called()

    def test_periode_invalide(self, _now):
        self.set_id()
        self.assertEqual(self.client.get("/api/edt?from=2026-12-07").status_code, 400)
        self.assertEqual(self.client.get("/api/edt?from=2026-12-07&to=2027-06-01").status_code, 400)

    @mock.patch("ecole.lise.requests.get")
    def test_changement_et_suppression_effacent_le_cache(self, get, _now):
        get.return_value = resp(ICS)
        self.set_id()
        self.week()
        key = f"lise:{lise.fingerprint(LISE_ID)}"
        self.assertIsNotNone(cache.get(key))
        self.set_id("2025-0046")
        self.assertIsNone(cache.get(key))
        self.week()
        key2 = f"lise:{lise.fingerprint('2025-0046')}"
        self.assertIsNotNone(cache.get(key2))
        self.client.post("/api/me/delete", {"confirm": True}, format="json")
        self.assertIsNone(cache.get(key2))
