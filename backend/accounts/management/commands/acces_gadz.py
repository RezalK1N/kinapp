"""Bilan du filtre « is gadz / is conscrit » (accounts/gadz.py). Lecture seule de
niki ; --deconnecter ferme les sessions Kinapp ouvertes des PG qui n'y ont plus droit."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from accounts.gadz import flag_columns


class Command(BaseCommand):
    help = "Combien de comptes niki ont accès à Kinapp (cases gadz/conscrit) ; option --deconnecter."

    def add_arguments(self, parser):
        parser.add_argument("--deconnecter", action="store_true",
                            help="Supprime les sessions Kinapp des PG désormais refusés.")

    def handle(self, *args, deconnecter=False, **opts):
        c = settings.NIKI
        if "niki" not in connections.databases or not c["DB_PROFILE_TABLE"]:
            raise CommandError("niki n'est pas configuré (NIKI_DATABASE_URL).")
        cols = flag_columns("niki")
        self.stdout.write(f"Cases lues dans niki : {', '.join(cols) or 'aucune (GRANT manquant ?) : filtre désactivé'}")
        q = connections["niki"].ops.quote_name
        flag_cols = "".join(f", p.{q(n)}" for n in cols)
        sql = (f"SELECT u.{q(c['DB_COL_USERNAME'])}, u.{q(c['DB_COL_ACTIVE'])}, p.{q(c['DB_COL_PROMS'])}{flag_cols}"
               f" FROM {q(c['DB_TABLE'])} u LEFT JOIN {q(c['DB_PROFILE_TABLE'])} p"
               f" ON p.{q(c['DB_PROFILE_FK'])} = u.{q(c['DB_COL_ID'])}")
        with connections["niki"].cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
        niki = {}
        per_col = [0] * len(cols)
        for username, active, proms, *flags in rows:
            if not active:
                continue
            for i, v in enumerate(flags):
                per_col[i] += bool(v)
            niki[username] = (str(proms or ""), any(flags) if cols else True)
        reg = sum(1 for _, r in niki.values() if r)
        self.stdout.write(f"Comptes niki actifs : {len(niki)} ; cochés gadz ou conscrit : {reg}"
                          + "".join(f" ; {n} : {k}" for n, k in zip(cols, per_col)))

        # PG déjà venus sur Kinapp (un profil) : ont-ils encore le droit de se connecter ?
        from accounts.models import Profile

        refused = [p.user for p in Profile.objects.select_related("user").filter(user__is_superuser=False)
                   if not niki.get(p.user.username, ("", False))[1]]
        self.stdout.write(f"Profils Kinapp : {Profile.objects.count()} ; désormais refusés : {len(refused)}")
        if deconnecter and refused:
            from django.contrib.sessions.models import Session

            ids = {u.pk for u in refused}
            n = 0
            for s in Session.objects.all():
                if s.get_decoded().get("_auth_user_id") in {str(i) for i in ids}:
                    s.delete()
                    n += 1
            self.stdout.write(f"Sessions fermées : {n}")
        elif refused:
            self.stdout.write("Relancer avec --deconnecter pour fermer leurs sessions.")
