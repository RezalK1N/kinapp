"""Moteur PostgreSQL pour la BDD de niki uniquement.

niki tourne sur PostgreSQL 13, que Django 5.2 refuse par défaut (14 minimum). Kinapp
ne fait que de simples SELECT en lecture seule sur cette base : on désactive donc la
vérification de version pour cet alias, et seulement lui.
"""
from django.db.backends.postgresql.base import DatabaseWrapper as PostgresWrapper


class DatabaseWrapper(PostgresWrapper):
    def check_database_version_supported(self):
        pass
