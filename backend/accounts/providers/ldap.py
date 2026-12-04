"""Lecture de l'annuaire LDAP : groupes -> rôles Kinapp.

LDAP de la rez : base dc=rezal,dc=fr, utilisateurs ou=users (cn = identifiant niki),
groupes groupOfNames ou=groups. Bind anonyme autorisé (LDAP_BIND_DN vide). Pas de
bucque dans le LDAP : la fiche PG vient de niki.

Tout est paramétrable par variables d'environnement LDAP_* car on ne connaît pas
encore le schéma exact de l'annuaire de la rez.
"""
import logging

from django.conf import settings
from ldap3 import ALL_ATTRIBUTES, SUBTREE, Connection, Server
from ldap3.utils.conv import escape_filter_chars

log = logging.getLogger(__name__)


class LdapDirectory:
    def __init__(self, conf=None):
        self.conf = conf or settings.LDAP

    def _connect(self, user=None, password=None) -> Connection:
        server = Server(self.conf["URI"], connect_timeout=5)
        return Connection(
            server,
            user=user if user is not None else (self.conf["BIND_DN"] or None),
            password=password if password is not None else (self.conf["BIND_PASSWORD"] or None),
            auto_bind=True,
            receive_timeout=5,
        )

    def find_user(self, conn: Connection, username: str):
        flt = self.conf["USER_FILTER"].format(username=escape_filter_chars(username))
        conn.search(self.conf["USER_BASE"], flt, SUBTREE, attributes=ALL_ATTRIBUTES)
        return conn.entries[0] if conn.entries else None

    def check_password(self, username: str, password: str) -> bool:
        """Bind avec les identifiants du PG (méthode NIKI_METHOD=ldap_bind)."""
        if not password:
            return False
        with self._connect() as conn:
            entry = self.find_user(conn, username)
        if entry is None:
            return False
        try:
            with self._connect(user=entry.entry_dn, password=password):
                return True
        except Exception:  # ldap3 lève des erreurs variées selon la cause
            return False

    def lookup(self, username: str) -> dict:
        """Renvoie {"roles": [...], "bucque": ..., "fams": ..., "proms": ...}."""
        result = {"roles": [], "groups": [], "bucque": "", "fams": "", "proms": ""}
        if not self.conf["URI"]:
            log.warning("LDAP_URI vide : aucun rôle lu pour %s", username)
            return result
        with self._connect() as conn:
            entry = self.find_user(conn, username)
            if entry is None:
                return result
            for key, attr in (("bucque", "ATTR_BUCQUE"), ("fams", "ATTR_FAMS"), ("proms", "ATTR_PROMS")):
                name = self.conf[attr]
                if name and name in entry:
                    result[key] = str(entry[name].value or "")
            flt = self.conf["GROUP_FILTER"].format(
                dn=escape_filter_chars(entry.entry_dn), username=escape_filter_chars(username)
            )
            conn.search(self.conf["GROUP_BASE"] or self.conf["USER_BASE"], flt, SUBTREE, attributes=["cn"])
            groups = {str(g.cn.value) for g in conn.entries if "cn" in g}
        mapping = {k.strip().lower(): v.strip() for k, v in self.conf["GROUP_ROLE_MAP"].items()}
        result["groups"] = sorted(groups)
        # Un groupe peut donner plusieurs rôles : "zt_cercle=zio|admin".
        result["roles"] = sorted(
            {r.strip() for g in groups if g.lower() in mapping for r in mapping[g.lower()].split("|") if r.strip()}
        )
        return result
