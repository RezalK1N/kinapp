"""Qui entre dans le nouveau site Kfet, et qui y fait quoi.

1. La porte (`can_enter`) : tant que le site est en test, seuls les membres des groupes LDAP
   de CAISSE["ACCESS_GROUPS"] (team_rezal), CAISSE["VIEW_GROUPS"] et CAISSE["TREASURER_GROUPS"]
   (Grip'ssO) entrent, quels que soient leurs autres droits.
   Groupes lus en direct (cache 5 min), donc un retrait s'applique sans reconnexion.
2. Les droits (`Rights`) : la team Rézal a tout ; VIEW_GROUPS consulte tout (droit « stats »
   partout) ; TREASURER_GROUPS a en plus la trésorerie ; l'onglet Administration en donne
   d'autres, par point de vente ou partout.
   Le degré (0 à 5, comme l'ancien site) ouvre les articles spéciaux et, à partir des seuils
   de `Config`, les actions sur les soldes : recharger, donner, corriger.
3. Le poste (`Rights.at_register`) : sauf droit « hors des caisses », l'argent et le stock ne
   se touchent que depuis une adresse IP déclarée pour ce point de vente.
"""
import ipaddress

from django.conf import settings

from .models import MAX_LEVEL, Config, Right

DEBIT = "debit"
NEGATIVE = "negative"
PRODUCTS = "products"
ACCOUNTS = "accounts"
STATS = "stats"
TREASURY = "treasury"
MARKET = "market"
ADMIN = "admin"
TOPUP = "topup"
GIFT = "gift"
ADJUST = "adjust"

# Droits à cocher dans l'onglet Administration.
PERMS = {
    DEBIT: "Débucquer, inscrire aux repas",
    NEGATIVE: "Débucquer en négat's",
    PRODUCTS: "Produits, stocks et appros",
    ACCOUNTS: "Ajouter et modifier des PG",
    STATS: "Stats et exports",
    TREASURY: "Trésorerie : repas, revient et marge, fiche du mois",
    MARKET: "Bourse de Wall Street",
    ADMIN: "Administration",
}
# Droits ouverts par le degré, à partir du seuil réglé dans `Config.<droit>_level`.
BY_LEVEL = {
    TOPUP: "Recharger",
    GIFT: "Donner du solde",
    ADJUST: "Corriger un solde, créditer un groupe, tout annuler",
}
LABELS = PERMS | BY_LEVEL
ALL = frozenset(LABELS)


def is_team(user) -> bool:
    """Membre d'un groupe qui a tous les droits (CAISSE["ADMIN_GROUPS"])."""
    return _in_groups(user, settings.CAISSE["ADMIN_GROUPS"])


def is_viewer(user) -> bool:
    """Membre d'un groupe qui consulte tout le site (CAISSE["VIEW_GROUPS"])."""
    return _in_groups(user, settings.CAISSE["VIEW_GROUPS"])


def is_treasurer(user) -> bool:
    return _in_groups(user, settings.CAISSE["TREASURER_GROUPS"])


def _in_groups(user, wanted) -> bool:
    if not user or not user.is_authenticated or not user.is_active:
        return False
    from accounts import roles as R
    from content.audiences import user_groups

    wanted = set(wanted)
    if wanted & user_groups(user):
        return True
    # Sans LDAP (dev, comptes fictifs), le rôle « rezal » remplace le groupe team_rezal.
    return not settings.LDAP["URI"] and "team_rezal" in wanted and R.has_any_role(user, {R.REZAL})


def can_enter(user) -> bool:
    groups = settings.CAISSE["ACCESS_GROUPS"]
    if groups:
        return _in_groups(user, groups) or is_viewer(user) or is_treasurer(user)
    return is_team(user) or is_viewer(user) or is_treasurer(user) or bool(_rows(user))


def _rows(user) -> list:
    if not user or not user.is_authenticated:
        return []
    return list(Right.objects.filter(user=user, active=True))


def parse_networks(text) -> list:
    """« 192.0.2.10, 192.0.2.0/28 » -> réseaux. ValueError si illisible."""
    return [ipaddress.ip_network(x.strip(), strict=False) for x in (text or "").replace(";", ",").split(",") if x.strip()]


def ip_matches(ip, text) -> bool:
    try:
        address = ipaddress.ip_address(ip or "")
        return any(address in n for n in parse_networks(text))
    except ValueError:
        return False


class Rights:
    """Droits d'une personne, calculés une fois par requête."""

    def __init__(self, user, ip=None):
        self.team = is_team(user)
        self.ip = ip
        self.by_entity: dict = {}
        self.levels: dict = {}
        self.remote: set = set()
        if self.team:
            return
        config = Config.objects.filter(pk=1).first() or Config()
        self._needed = {p: getattr(config, f"{p}_level") for p in BY_LEVEL}
        for r in _rows(user):
            perms = set(PERMS) & set(r.perms)
            self.by_entity[r.entity_id] = perms | ({TREASURY} if ADMIN in perms else set())
            self.levels[r.entity_id] = min(r.level, MAX_LEVEL)
            if r.remote:
                self.remote.add(r.entity_id)
        extra = ({STATS} if is_viewer(user) else set()) | ({STATS, TREASURY} if is_treasurer(user) else set())
        if extra:
            self.by_entity[None] = self.by_entity.get(None, set()) | extra

    def at_register(self, entity) -> bool:
        return self.team or bool(self.remote & {None, entity.pk}) or ip_matches(self.ip, entity.register_ips)

    def level(self, entity_id) -> int:
        return MAX_LEVEL if self.team else max(self.levels.get(None, 0), self.levels.get(entity_id, 0))

    def on(self, entity_id) -> frozenset:
        if self.team:
            return ALL
        perms = self.by_entity.get(None, set()) | self.by_entity.get(entity_id, set())
        # Le degré ne vaut que pour quelqu'un qui débucque : un accès en lecture ne touche à aucun solde.
        level = self.level(entity_id) if DEBIT in perms else -1
        return frozenset(perms | {p for p, needed in self._needed.items() if level >= needed})

    def has(self, perm, entity_id) -> bool:
        return perm in self.on(entity_id)

    def everywhere(self, perm) -> bool:
        """Droit donné pour tous les points de vente."""
        return self.team or perm in self.by_entity.get(None, set())

    def anywhere(self, perm) -> bool:
        return self.team or any(perm in p for p in self.by_entity.values())

    def sees(self, entity_id) -> bool:
        return bool(self.on(entity_id))
