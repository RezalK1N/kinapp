"""Connexion avec le compte niki (le compte wifi).

Trois méthodes possibles (NIKI_METHOD) :

- db (par défaut) : lecture seule de la BDD niki (NIKI_DATABASE_URL) : hash de
  mot de passe Django dans auth_user, bucque / fam's / prom's dans
  appuser_utilisateur. Ne demande aucune modification de niki.
- http : niki expose un petit endpoint qui vérifie un couple
  identifiant / mot de passe (voir docs/niki.md pour le contrat et un exemple de vue).
- NIKI_METHOD=ldap_bind : les comptes niki sont aussi dans le LDAP, on fait un bind.

Les rôles sont ensuite lus dans le LDAP.
"""
import logging

import requests
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import connections
from django.utils import timezone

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
        """Vérifie le mot de passe dans la BDD niki et lit la fiche PG.

        niki utilise l'héritage multi-tables de Django : auth_user (compte) et
        appuser_utilisateur (fiche PG, clé user_ptr_id -> auth_user.id).
        """
        if self.db_alias not in connections.databases:
            raise RuntimeError("NIKI_DATABASE_URL n'est pas défini.")
        c = self.conf
        conn = connections[self.db_alias]
        q = conn.ops.quote_name

        def col(alias, name):
            return f"{alias}.{q(name)}" if name else "NULL"

        select = [
            col("u", c["DB_COL_PASSWORD"]),
            col("u", c["DB_COL_FIRST_NAME"]),
            col("u", c["DB_COL_LAST_NAME"]),
            col("u", c["DB_COL_EMAIL"]),
            col("u", c["DB_COL_ACTIVE"]),
        ]
        join = ""
        pt = c["DB_PROFILE_TABLE"]
        if pt:
            select += [
                col("p", c["DB_COL_BUCQUE"]),
                col("p", c["DB_COL_FAMS"]),
                col("p", c["DB_COL_PROMS"]),
                col("p", c["DB_COL_COTIZ"]),
                col("p", c["DB_COL_EXPIRATION"]),
            ]
            join = f" LEFT JOIN {q(pt)} p ON p.{q(c['DB_PROFILE_FK'])} = u.{q(c['DB_COL_ID'])}"
        else:
            select += ["NULL"] * 5
        sql = f"SELECT {', '.join(select)} FROM {q(c['DB_TABLE'])} u{join} WHERE u.{q(c['DB_COL_USERNAME'])} = %s"
        with conn.cursor() as cur:
            cur.execute(sql, [username])
            row = cur.fetchone()
        if row is None:
            make_password(password)  # même durée qu'un mauvais mot de passe
            return None
        hashed, first, last, email, active, bucque, fams, proms, cotiz, expiration = row
        if not hashed or not check_password(password, hashed):
            return None
        if c["DB_COL_ACTIVE"] and not active:
            return None
        if c["REQUIRE_COTIZ"] and not cotiz:
            log.info("connexion refusée à %s : pas de cotiz", username)
            return None
        if c["CHECK_EXPIRATION"] and expiration is not None:
            exp = expiration.date() if hasattr(expiration, "date") else expiration
            if exp < timezone.localdate():
                log.info("connexion refusée à %s : compte expiré", username)
                return None
        return {
            "first_name": first or "",
            "last_name": last or "",
            "email": email or "",
            "bucque": str(bucque or ""),
            "fams": str(fams or ""),
            "proms": str(proms or ""),
        }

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
            # La fiche PG de niki fait foi ; le LDAP ne sert que de secours.
            bucque=data.get("bucque") or info["bucque"],
            fams=data.get("fams") or info["fams"],
            proms=data.get("proms") or info["proms"],
            roles=info["roles"],
        )
