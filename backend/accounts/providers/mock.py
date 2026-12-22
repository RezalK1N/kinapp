"""Comptes fictifs pour développer sans niki ni LDAP.

Mot de passe commun : "kinapp". Interdit en production (voir settings).
"""
from .base import Identity, IdentityProvider

MOCK_PASSWORD = "kinapp"

MOCK_USERS = {
    "pg": Identity("pg", "Jean", "Dupont", "pg@example.org", "Zgeg 42", "46", "224", [], "06 00 00 00 00"),
    "comm": Identity("comm", "Camille", "Martin", "comm@example.org", "Kom'", "87", "224", ["comm"], "06 00 00 00 01"),
    "admin": Identity("admin", "Alex", "Bernard", "admin@example.org", "Rézal", "77", "223", ["admin"], "06 00 00 00 02"),
    "zikfet": Identity("zikfet", "Sam", "Petit", "zikfet@example.org", "Zi'Kfet", "54", "224", ["zikfet"], "06 00 00 00 03"),
    "rezal": Identity("rezal", "Lou", "Moreau", "rezal@example.org", "Clio", "46-77", "225", ["admin", "rezal"], "06 00 00 00 04"),
    # Ni « is gadz » ni « is conscrit » dans niki : connexion refusée avec un message dédié.
    "nongadz": Identity("nongadz", "Paul", "Durand", "", "", "", "226", [], "", registered=False),
}


class MockProvider(IdentityProvider):
    def authenticate(self, username, password):
        identity = MOCK_USERS.get(username)
        if identity and password == MOCK_PASSWORD:
            return identity
        return None
