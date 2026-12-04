from django.conf import settings

from .base import Identity, IdentityProvider


def get_provider() -> IdentityProvider:
    mode = settings.KINAPP_AUTH_MODE
    if mode == "mock":
        from .mock import MockProvider

        return MockProvider()
    if mode == "niki":
        from .niki import NikiProvider

        return NikiProvider()
    raise ValueError(f"KINAPP_AUTH_MODE inconnu : {mode!r}")


__all__ = ["Identity", "IdentityProvider", "get_provider"]
