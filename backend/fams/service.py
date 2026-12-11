"""Arbre de la fam's du PG connecté : qui il est dans le tableau, qui est dans sa fam's,
quels numéros montrer.

Confidentialité : l'API ne prend **aucun paramètre** ; elle renvoie seulement l'arbre de
la fam's du PG connecté. Sa fam's vient de sa fiche du tableau (rapprochée à l'import par
son compte niki), sinon de niki/Kfet, **jamais** de la fam's saisie dans son Profil
(sinon on pourrait se déclarer d'une autre fam's pour en lire les numéros).
« Masquer mon numéro » (Profil) cache aussi le numéro du tableau.
"""
import logging

from accounts.directory import proms_numbers

from .models import FamsMember
from .parse import fold, parse_fams
from .tree import Node, build

log = logging.getLogger(__name__)
ME_ID = -1  # PG connecté absent du tableau


def _node(m: FamsMember) -> Node:
    return Node(m.id, m.proms, frozenset(m.main or ()), frozenset(m.micro or ()))


def find_me(user, members: list[FamsMember]) -> FamsMember | None:
    """Fiche du tableau du PG connecté : par compte niki, sinon par nom et prom's."""
    mine = [m for m in members if m.username and m.username == user.get_username()]
    if mine:
        return max(mine, key=lambda m: m.proms)
    profile = getattr(user, "profile", None)
    proms = proms_numbers(profile.default_proms) if profile else []
    key = (fold(user.last_name), fold(user.first_name))
    if not all(key):
        return None
    same = [m for m in members if (fold(m.last_name), fold(m.first_name)) == key and (not proms or m.proms in proms)]
    return same[0] if len(same) == 1 else None


def _live_phones() -> dict[str, str]:
    """Blairal niki à jour des comptes actifs (vide si niki est injoignable)."""
    try:
        from accounts.directory import _entries

        return {e["username"]: e["phone"] for e in _entries() if e.get("phone")}
    except Exception:
        log.warning("niki injoignable : arbre des fam's avec les numéros du tableau seulement")
        return {}


def tree_for(user) -> dict:
    from accounts.models import Profile

    members = list(FamsMember.objects.all())
    me = find_me(user, members)
    if me is not None:
        start = _node(me)
        me_id, label, proms = me.id, me.fams, me.proms
    else:
        profile = getattr(user, "profile", None)
        fams = profile.default_fams if profile else ""
        p = proms_numbers(profile.default_proms) if profile else []
        parsed = parse_fams(fams)
        if not parsed.main or not p:
            return {"available": False, "reason": "no_fams", "nodes": [], "edges": []}
        start = Node(ME_ID, p[0], frozenset(parsed.main), frozenset(parsed.micro))
        me_id, label, proms = ME_ID, fams, p[0]
    if not members:
        return {"available": False, "reason": "not_imported", "nodes": [], "edges": []}

    kept, edges, micros = build([_node(m) for m in members], start)
    by_id = {m.id: m for m in members}
    usernames = {by_id[n.id].username for n in kept if n.id in by_id and by_id[n.id].username}
    hidden = set(Profile.objects.filter(user__username__in=usernames, hide_phone=True)
                 .values_list("user__username", flat=True))
    live = _live_phones() if usernames - hidden else {}
    nodes = []
    for n in kept:
        m = by_id.get(n.id)
        if m is None:  # le PG connecté, absent du tableau
            nodes.append({"id": ME_ID, "proms": n.proms, "fams": label, "bucque": user.profile.effective_bucque
                          if hasattr(user, "profile") else "", "first_name": user.first_name,
                          "last_name": user.last_name, "phone": "", "me": True, "micro": False})
            continue
        phone = "" if m.username in hidden else (live.get(m.username) or m.phone)
        nodes.append({"id": m.id, "proms": m.proms, "fams": m.fams, "bucque": m.bucque, "first_name": m.first_name,
                      "last_name": m.last_name, "phone": phone, "me": m.id == me_id, "micro": m.id in micros})
    return {
        "available": True,
        "fams": label,
        "proms": proms,
        "nodes": nodes,
        "edges": [{"from": a, "to": b, "micro": micro} for a, b, micro in edges],
    }
