"""Qui a droit à Kinapp : cases « is gadz » / « is conscrit » de niki.

Demande de Rézal (2026-12-10) :
- connexion seulement si une des deux cases est cochée. Bon mot de passe mais aucune
  case = message NOT_REGISTERED, pas « mot de passe incorrect » ;
- annuaire : mêmes comptes, et prom's >= 224 (les archis <= 223 sont déjà retirés par
  directory.is_archi, seuil KINAPP_DIRECTORY_ARCHI_MAX_PROMS).

Lecture seule de niki : kinapp_ro doit avoir le droit SELECT sur ces deux colonnes
(GRANT SELECT (is_gadz, is_conscrit) ON appuser_utilisateur TO kinapp_ro). Tant que ce
droit manque, les cases ne sont pas appliquées (état d'avant, erreur dans les logs) au
lieu de bloquer tout le monde.
"""
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, connections

log = logging.getLogger(__name__)

NOT_REGISTERED = "Vous n'êtes pas enregistré gadzarts, veuillez vous rapprocher du Rézal."
_COLS_KEY = "kinapp:niki-flag-cols"


class NotRegistered(Exception):
    """Bon mot de passe niki, mais pas le droit d'utiliser Kinapp."""


def flag_columns(alias: str = "niki", conf: dict | None = None) -> list[str]:
    """Colonnes « is gadz » / « is conscrit » configurées ET lisibles par kinapp_ro
    (testé une fois toutes les 10 min). Liste vide = filtre désactivé."""
    c = conf or settings.NIKI
    wanted = [n for n in (c.get("DB_COL_IS_GADZ"), c.get("DB_COL_IS_CONSCRIT")) if n]
    if not wanted or not c["DB_PROFILE_TABLE"] or alias not in connections.databases:
        return []
    key = f"{_COLS_KEY}:{alias}:{c['DB_PROFILE_TABLE']}:{','.join(wanted)}"
    cols = cache.get(key)
    if cols is None:
        conn = connections[alias]
        q = conn.ops.quote_name
        cols = []
        for name in wanted:
            # Savepoint si on est dans une transaction : sous PostgreSQL une erreur de droits
            # la casserait sinon. Hors transaction (prod, autocommit), rien à faire.
            sid = conn.savepoint() if conn.in_atomic_block else None
            try:
                with conn.cursor() as cur:
                    cur.execute(f"SELECT p.{q(name)} FROM {q(c['DB_PROFILE_TABLE'])} p WHERE 1 = 0")
                cols.append(name)
                if sid:
                    conn.savepoint_commit(sid)
            except DatabaseError:
                if sid:
                    conn.savepoint_rollback(sid)
                log.error("niki : colonne %s illisible (GRANT SELECT manquant ?) : filtre gadz/conscrit "
                          "désactivé pour elle", name)
        cache.set(key, cols, 600)
    return cols


def registered_where(alias: str = "niki", table_alias: str = "p") -> tuple[str, list]:
    """Condition SQL « coché gadz ou conscrit », ou ("", []) si le filtre est désactivé."""
    cols = flag_columns(alias)
    if not cols:
        return "", []
    q = connections[alias].ops.quote_name
    return "(" + " OR ".join(f"{table_alias}.{q(n)} = %s" for n in cols) + ")", [True] * len(cols)

