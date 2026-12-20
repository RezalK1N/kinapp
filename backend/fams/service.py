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
from .parse import display_fams, fold, parse_fams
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


def _start(user, members: list[FamsMember]):
    """(nœud de départ, id, fam's affichée, prom's) du PG connecté, ou None."""
    me = find_me(user, members)
    if me is not None:
        return _node(me), me.id, me.fams, me.proms
    profile = getattr(user, "profile", None)
    fams = profile.default_fams if profile else ""
    p = proms_numbers(profile.default_proms) if profile else []
    parsed = parse_fams(fams)
    if not parsed.main or not p:
        return None
    return Node(ME_ID, p[0], frozenset(parsed.main), frozenset(parsed.micro)), ME_ID, fams, p[0]


def tree_ids(user) -> set[int]:
    """Fiches de l'arbre du PG connecté (les seules qu'il peut modifier)."""
    members = list(FamsMember.objects.all())
    st = _start(user, members)
    if st is None or not members:
        return set()
    kept, _, _ = build([_node(m) for m in members], st[0])
    return {n.id for n in kept if n.id != ME_ID}


def tree_for(user) -> dict:
    from accounts.models import Profile

    members = list(FamsMember.objects.all())
    st = _start(user, members)
    if st is None:
        return {"available": False, "reason": "no_fams", "nodes": [], "edges": []}
    start, me_id, label, proms = st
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
                      "last_name": m.last_name, "phone": phone, "me": m.id == me_id, "micro": m.id in micros,
                      "added": bool(m.added_by)})
    return {
        "available": True,
        "fams": label,
        "proms": proms,
        "nodes": nodes,
        "edges": [{"from": a, "to": b, "micro": micro} for a, b, micro in edges],
    }


# --- Modification de l'arbre par les PG de la fam's -------------------------------------

CURRENT_PROMS_OFFSET = 1800


class EditError(Exception):
    pass


def _clean(data: dict, partial: bool) -> dict:
    """Champs acceptés d'une fiche (texte simple, longueurs bornées)."""
    import datetime

    out: dict = {}
    for key, size in (("bucque", 100), ("first_name", 100), ("last_name", 100)):
        if key in data:
            v = str(data[key] or "").strip()
            if len(v) > size or any(ord(c) < 32 for c in v):
                raise EditError("Texte trop long ou invalide.")
            out[key] = v
    if "proms" in data or not partial:
        try:
            proms = int(data.get("proms"))
        except (TypeError, ValueError):
            raise EditError("Prom's invalide.")
        if not 150 <= proms <= datetime.date.today().year - CURRENT_PROMS_OFFSET + 1:
            raise EditError("Prom's invalide.")
        out["proms"] = proms
    if "fams" in data or not partial:
        raw = str(data.get("fams") or "").strip()
        if len(raw) > 120 or any(ord(c) < 32 for c in raw):
            raise EditError("Fam's trop longue ou invalide.")
        parsed = parse_fams(raw)
        if not parsed.ok:
            raise EditError("Fam's illisible : écris-la comme dans le tableau (« 46-77 », « 127µ20 »).")
        out.update(fams=display_fams(raw), main=parsed.main, micro=parsed.micro)
    return out


def _check_in_tree(user, pk: int | None):
    """Annule (exception) si la fiche ou le PG connecté sortent de l'arbre."""
    ids = tree_ids(user)
    if pk is not None and pk not in ids:
        raise EditError("Cette fam's ne se rattache pas à ton arbre : vérifie le numéro et la prom's.")


def add_member(user, data: dict) -> FamsMember:
    from django.db import transaction

    fields = _clean(data, partial=False)
    if not (fields.get("bucque") or fields.get("last_name")):
        raise EditError("Indique au moins une bucque ou un nom.")
    with transaction.atomic():
        m = FamsMember.objects.create(locked=True, added_by=user.get_username(), **fields)
        _check_in_tree(user, m.id)
    return m


def update_member(user, pk: int, data: dict) -> FamsMember:
    from django.db import transaction

    if pk not in tree_ids(user):
        raise PermissionError
    fields = _clean(data, partial=True)
    with transaction.atomic():
        m = FamsMember.objects.select_for_update().get(pk=pk)
        for k, v in fields.items():
            setattr(m, k, v)
        m.locked = True
        m.save()
        if not (m.bucque or m.last_name):
            raise EditError("Indique au moins une bucque ou un nom.")
        _check_in_tree(user, m.id)
    return m


def delete_member(user, pk: int):
    """Seules les fiches ajoutées dans Kinapp se suppriment (celles du tableau : /admin)."""
    if pk not in tree_ids(user):
        raise PermissionError
    m = FamsMember.objects.get(pk=pk)
    if not m.added_by:
        raise EditError("Cette fiche vient du tableau : demande au Rézal de la retirer.")
    m.delete()
