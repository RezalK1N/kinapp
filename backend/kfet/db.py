"""Accès en lecture seule à la BDD de GestionKIN.

MySQL 5.5 en latin1, dates en timestamps Unix (entiers). On passe par PyMySQL
directement : Django 5.2 refuse MySQL < 8 et on n'a besoin que de SELECT.

Toutes les requêtes utilisent des paramètres %s, ce qui permet aux tests de les
rejouer sur la base SQLite de test via un curseur Django.
"""
from contextlib import contextmanager
from urllib.parse import unquote, urlparse

from django.conf import settings

# Les tests remplacent ceci par un alias de connexion Django.
TEST_ALIAS = None


class KfetUnavailable(Exception):
    pass


def enabled() -> bool:
    return bool(TEST_ALIAS or settings.KFET["DATABASE_URL"])


@contextmanager
def cursor():
    if TEST_ALIAS:
        from django.db import connections

        with connections[TEST_ALIAS].cursor() as cur:
            yield cur
        return
    url = settings.KFET["DATABASE_URL"]
    if not url:
        raise KfetUnavailable("KFET_DATABASE_URL n'est pas défini.")
    import pymysql

    u = urlparse(url)
    try:
        conn = pymysql.connect(
            host=u.hostname, port=u.port or 3306, user=unquote(u.username or ""), password=unquote(u.password or ""),
            database=u.path.lstrip("/"), charset=settings.KFET["CHARSET"], connect_timeout=5, read_timeout=30,
            autocommit=True,
        )
    except pymysql.MySQLError as e:
        raise KfetUnavailable(str(e)) from e
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


def fix_text(value):
    """Les vieilles applis PHP rangent souvent de l'UTF-8 dans des colonnes latin1 :
    « JÃ©rÃ´me » redevient « Jérôme ». Une vraie chaîne latin1 reste intacte."""
    if isinstance(value, str) and not value.isascii():
        try:
            return value.encode("latin1").decode("utf8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value
    return value


def as_stored(text: str) -> list[str]:
    """Variantes d'un texte de recherche telles qu'elles peuvent être stockées en base."""
    variants = [text]
    if not text.isascii():
        try:
            variants.append(text.encode("utf8").decode("latin1"))
        except UnicodeDecodeError:
            pass
    return variants


def fetch(sql: str, params=()) -> list[dict]:
    with cursor() as cur:
        cur.execute(sql, list(params))
        cols = [c[0] for c in cur.description]
        return [{c: fix_text(v) for c, v in zip(cols, row)} for row in cur.fetchall()]
