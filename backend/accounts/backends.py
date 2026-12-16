from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend

from . import roles as R
from .gadz import NotRegistered
from .models import Profile
from .providers import get_provider


class KinappBackend(BaseBackend):
    """Backend Django : délègue la vérification au fournisseur (mock ou niki)
    puis synchronise l'utilisateur local et son profil."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        identity = get_provider().authenticate(username.strip(), password)
        if identity is None:
            return None
        if identity.registered is False:
            # Pas une PermissionDenied : authenticate() de Django l'avalerait.
            raise NotRegistered(identity.username)
        return sync_user(identity)

    def get_user(self, user_id):
        User = get_user_model()
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None


def sync_user(identity):
    User = get_user_model()
    user, created = User.objects.get_or_create(username=identity.username)
    if created:
        user.set_unusable_password()  # le mot de passe reste dans niki
    user.first_name = identity.first_name
    user.last_name = identity.last_name
    user.email = identity.email
    is_admin = R.ADMIN in identity.roles or any(R.ADMIN in R.IMPLIED_ROLES.get(r, ()) for r in identity.roles)
    # Les admins Kinapp ont accès à /admin (modération, dépannage).
    user.is_staff = is_admin or user.is_superuser
    user.save()
    sync_admin_groups(user, identity.roles)
    Profile.objects.update_or_create(
        user=user,
        defaults={
            "bucque": identity.bucque,
            "fams": identity.fams,
            "proms": identity.proms,
            "roles": sorted(set(identity.roles)),
            "niki_phone": identity.phone[:30],
        },
    )
    return user


def sync_admin_groups(user, roles):
    """Groupes de permissions de /admin selon les rôles (R.ADMIN_GROUPS) : ajoutés ou
    retirés à chaque connexion, donc toujours alignés sur le LDAP."""
    from django.contrib.auth.models import Group, Permission
    from django.db.models import Q

    roles = set(roles)
    for role, name, specs in R.ADMIN_GROUPS:
        group, created = Group.objects.get_or_create(name=name)
        which = Q(pk__in=[])
        for spec in specs:
            app, _, model = spec.partition(".")
            which |= Q(content_type__app_label=app, content_type__model=model) if model else Q(content_type__app_label=app)
        perms = Permission.objects.filter(which)
        if created or group.permissions.count() != perms.count():
            group.permissions.set(perms)
        if role in roles:
            user.groups.add(group)
        else:
            user.groups.remove(group)
