"""Connexion avec le compte niki (le compte wifi).

Trois méthodes possibles (NIKI_METHOD) :

- db (par défaut) : lecture en lecture seule de la table des comptes de niki
  (NIKI_DATABASE_URL) et vérification du hash de mot de passe Django. Ne demande
  aucune modification de niki.
- http : niki expose un petit endpoint qui vérifie un couple
  identifiant / mot de passe (voir docs/niki.md pour le contrat et un exemple de vue).
- NIKI_METHOD=ldap_bind : les comptes niki sont aussi dans le LDAP, on fait un bind.

Dans les deux cas, les rôles et la fiche PG sont ensuite lus dans le LDAP.
"""
import logging

import requests
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import connections

from .base import Identity, IdentityProvider
from .ldap import LdapDirectory

log = logging.getLogger(__name__)


class NikiProvider(IdentityProvider):
    def __init__(self, directory: LdapDirectory | None = None, db_alias: str = "niki"):
        self.conf = settings.NIKI
        self.db_alias = db_alias
        self.directory = directory or LdapDirectory()

    def _check_http(self, username, password) -> dict | None:
        if not self.conf["LOGIN_URL"]:
            raise RuntimeError("NIKI_LOGIN_URL n'est pas défini.")
        headers = {"Authorization": f"Bearer {self.conf['API_TOKEN']}"} if self.conf["API_TOKEN"] else {}
        try:
            resp = requests.post(
                self.conf["LOGIN_URL"],
                json={"username": username, "password": password},
                headers=headers,
                timeout=self.conf["TIMEOUT"],
            )
        except requests.RequestException:
            log.exception("niki injoignable")
            raise
        if resp.status_code != 200:
            return None
        return resp.json()

    def _check_db(self, username, password) -> dict | None:
        if self.db_alias not in connections.databases:
            raise RuntimeError("NIKI_DATABASE_URL n'est pas défini.")
        c = self.conf
        conn = connections[self.db_alias]
        q = conn.ops.quote_name
        cols = [c["DB_COL_USERNAME"], c["DB_COL_PASSWORD"], c["DB_COL_FIRST_NAME"], c["DB_COL_LAST_NAME"], c["DB_COL_EMAIL"]]
        select = ", ".join(q(col) if col else "''" for col in cols)
        active = f" AND {q(c['DB_COL_ACTIVE'])} = %s" if c["DB_COL_ACTIVE"] else ""
        sql = f"SELECT {select} FROM {q(c['DB_TABLE'])} WHERE {q(c['DB_COL_USERNAME'])} = %s{active}"
        params = [username] + ([True] if active else [])
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
        if row is None:
            make_password(password)  # même durée qu'un mauvais mot de passe
            return None
        _, hashed, first, last, email = row
        if not hashed or not check_password(password, hashed):
            return None
        return {"first_name": first or "", "last_name": last or "", "email": email or ""}

    def authenticate(self, username, password):
        if not username or not password:
            return None
        method = self.conf["METHOD"]
        if method == "db":
            data = self._check_db(username, password)
            if data is None:
                return None
        elif method == "http":
            data = self._check_http(username, password)
            if data is None:
                return None
        elif method == "ldap_bind":
            if not self.directory.check_password(username, password):
                return None
            data = {}
        else:
            raise ValueError(f"NIKI_METHOD inconnu : {method!r}")

        info = self.directory.lookup(username)
        return Identity(
            username=username,
            first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""),
            email=data.get("email", ""),
            bucque=info["bucque"] or data.get("bucque", ""),
            fams=info["fams"] or data.get("fams", ""),
            proms=info["proms"] or data.get("proms", ""),
            roles=info["roles"],
        )
