"""Comptes fictifs pour développer sans niki ni LDAP.

Mot de passe commun : "kinapp". Interdit en production (voir settings).
"""
from .base import Identity, IdentityProvider

MOCK_PASSWORD = "kinapp"

MOCK_USERS = {
    "pg": Identity("pg", "Jean", "Dupont", "pg@example.org", "Zgeg 42", "112", "224", []),
    "comm": Identity("comm", "Camille", "Martin", "comm@example.org", "Kom'", "87", "224", ["comm"]),
    "admin": Identity("admin", "Alex", "Bernard", "admin@example.org", "Rézal", "23", "223", ["admin"]),
    "zikfet": Identity("zikfet", "Sam", "Petit", "zikfet@example.org", "Zi'Kfet", "54", "224", ["zikfet"]),
}


class MockProvider(IdentityProvider):
    def authenticate(self, username, password):
        identity = MOCK_USERS.get(username)
        if identity and password == MOCK_PASSWORD:
            return identity
        return None
