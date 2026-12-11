"""Règle de rattachement de l'arbre d'une fam's (fonctions pures, sans base).

Chaque PG porte des jetons : ``main`` (sa fam's, « 46-77 » = 46 et 77) et ``micro`` (fam's
qu'il microte, « 127µ20 » = 20). Deux PG de prom's voisines sont reliés quand ils ont un
jeton en commun, en suivant la fam's portée :

1. On part du PG connecté (ses jetons ``main`` ; s'il serait seul dans son arbre, ses
   jetons ``micro`` aussi) et on monte vers les prom's plus jeunes :
   chaque PG qui a un jeton en commun ajoute **toute** sa fam's s'il la partage
   (« 46 » rejoint « 46-77 » : la 77 entre dans l'arbre, c'est une fusion), mais seulement
   le jeton microté s'il ne fait que le microter (« 127µ20 » porte la 20, pas la 127).
2. Avec l'ensemble obtenu, on redescend de la prom's la plus jeune à la plus ancienne avec
   la même règle : là où une fam's composée se sépare, les branches se multiplient.
3. Un jeton sans personne une année (prom's absente du tableau, fam's sans conscrit non
   notée) reste ouvert : la branche saute l'année.

Liens : du plus jeune vers le plus ancien ; ``micro`` quand le jeton qui les relie est
microté d'un côté (trait pointillé dans l'appli).
"""
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    id: int
    proms: int
    main: frozenset
    micro: frozenset

    @property
    def tokens(self) -> frozenset:
        return self.main | self.micro


def carried(n: Node, wanted: set) -> set:
    """Jetons que ce PG transmet quand on l'atteint avec ``wanted``."""
    out = set(n.micro & wanted)
    if n.main & wanted:
        out |= n.main
    return out


def _walk(by_proms, order, wanted):
    """Parcourt les prom's dans ``order`` ; renvoie (PG retenus, liens, jetons finaux)."""
    wanted = set(wanted)
    kept: list[Node] = []
    edges: dict[tuple[int, int], bool] = {}
    open_ends: dict[str, list[Node]] = {}
    for p in order:
        matched = [n for n in by_proms.get(p, ()) if n.tokens & wanted]
        if not matched:
            continue
        new_ends: dict[str, list[Node]] = defaultdict(list)
        gained = set()
        for n in matched:
            kept.append(n)
            for t in n.tokens & wanted:
                for prev in open_ends.get(t, ()):
                    micro = t in n.micro or t in prev.micro
                    key = (prev.id, n.id)
                    edges[key] = edges.get(key, True) and micro
            for t in carried(n, wanted):
                new_ends[t].append(n)
            gained |= carried(n, wanted)
        open_ends.update(new_ends)
        wanted |= gained
    return kept, edges, wanted


def build(nodes: list[Node], start: Node) -> tuple[list[Node], list[tuple[int, int, bool]]]:
    """PG de l'arbre de la fam's de ``start`` et liens (plus jeune, plus ancien, micro)."""
    by_proms: dict[int, list[Node]] = defaultdict(list)
    for n in nodes:
        if n.tokens:
            by_proms[n.proms].append(n)
    if start not in by_proms[start.proms]:
        by_proms[start.proms].append(start)
    years = sorted(by_proms)
    # 1. vers les plus jeunes : la fam's telle qu'elle est aujourd'hui
    up = [p for p in years if p > start.proms]
    for seed in (set(start.main), set(start.tokens)):
        _, _, wanted = _walk(by_proms, up, seed or set(start.tokens))
        # 2. de la plus jeune à la plus ancienne
        kept, edges, _ = _walk(by_proms, list(reversed(years)), wanted)
        # Numéro nouveau, sans personne avant ni après (« 189µ50-100 ») : sa fam's est
        # celle qu'il microte.
        if len(kept) > 1 or not start.micro:
            break
    if start not in kept:  # PG sans fam's lisible : il reste seul dans son arbre
        kept.append(start)
    ids = {n.id for n in kept}
    return kept, [(a, b, m) for (a, b), m in edges.items() if a in ids and b in ids]
