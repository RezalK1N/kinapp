from dataclasses import dataclass, field


@dataclass
class Identity:
    """Ce qu'un fournisseur d'identité renvoie quand les identifiants sont bons."""

    username: str
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    bucque: str = ""
    fams: str = ""
    proms: str = ""
    roles: list[str] = field(default_factory=list)
    phone: str = ""  # sert seulement à retrouver la fiche Kfet, jamais affiché
    # Case « is gadz » ou « is conscrit » cochée dans niki ; None = non lu (filtre désactivé).
    registered: bool | None = None


class IdentityProvider:
    def authenticate(self, username: str, password: str) -> Identity | None:
        """Renvoie l'identité si les identifiants sont valides, sinon None."""
        raise NotImplementedError
