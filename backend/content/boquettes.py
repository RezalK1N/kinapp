"""Pages des boquettes : ce qu'elles font et qui y est.

- `GET /api/boquettes` : toutes les associations (canaux « groupe LDAP » proposés) ;
- `GET /api/boquettes/<clé>` : la page et ses membres ;
- `PATCH /api/boquettes/<clé>` : textes, logo, photo, publiée ou non (Zident, ou qui gère les canaux) ;
- `PATCH /api/boquettes/<clé>/membres/<login>` : ce qu'il fait, affiché ou masqué. Un membre peut
  aussi se masquer lui-même.

Les membres viennent du groupe LDAP (géré dans niki, jamais écrit ici), plus les Zidents du canal.
On ne montre que ceux de l'annuaire : les anciens restés dans le groupe n'y sont pas. Qui publie
pour la boquette se règle à part (`manage.association`)."""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.base import ContentFile
from django.http import Http404
from django.utils.text import slugify
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from . import audiences as A
from . import images, log
from .bools import channel_color
from .models import AssociationMember, AssociationPage, Audience, Bool
from .rights import rights_for
from .tags import PREFIX

logger = logging.getLogger(__name__)
TEXTS = {"tagline": 120, "about": 4000, "when": 277, "join": 277}
LOGO_PX = 320


def _check_terms(user):
    """Comme l'annuaire : on y lit des noms, donc règles d'usage acceptées."""
    from accounts.models import Profile
    from accounts.views import terms_accepted

    if not terms_accepted(Profile.objects.filter(user=user).first()):
        raise PermissionDenied("Accepte d'abord les règles d'usage.")


def _directory() -> dict:
    from accounts import directory

    try:
        return {e["username"].lower(): e for e in directory.entries()}
    except Exception:  # niki injoignable : la page reste lisible, sans ses membres
        logger.warning("annuaire illisible : boquettes sans leurs membres", exc_info=True)
        return {}


def _logins(a) -> set:
    return A.ldap_groups().get(a.value.strip().lower(), set()) | a.publisher_user_set()


def _url(request, f):
    return request.build_absolute_uri(f.url) if f else None


def _head(request, a, page, rights, shown) -> dict:
    """Ce qu'on voit d'une boquette dans la liste ; `shown` : la page est lisible par ce PG."""
    return {
        "key": a.key, "label": a.label, "color": channel_color(a), "tag": PREFIX + a.key,
        "published": bool(page and page.published),
        "tagline": page.tagline if shown else "",
        "logo": _url(request, page.logo) if shown else None,
        "role": "Zident" if a.pk in rights.zident_of else "Membre" if a.pk in rights.member_of else None,
        "can_manage": rights.manages(a),
    }


@api_view(["GET"])
def overview(request):
    _check_terms(request.user)
    rights = rights_for(request.user)
    pages = {p.audience_id: p for p in AssociationPage.objects.all()}
    out = []
    for a in Audience.objects.filter(kind=Audience.Kind.GROUP, active=True):
        page = pages.get(a.pk)
        out.append(_head(request, a, page, rights, bool(page and (page.published or rights.manages(a)))))
    return Response(sorted(out, key=lambda b: slugify(b["label"])))


def _members(a, manager) -> list:
    """Membres affichés ; pour qui gère, tous, avec leurs réglages."""
    from accounts.models import Profile

    people, logins, zidents = _directory(), _logins(a), a.publisher_user_set()
    settings = {m.username: m for m in a.member_settings.all()}
    avatars = {u.lower(): p for u, p in Profile.objects.exclude(avatar="").values_list("user__username", "avatar")}
    url = AssociationPage._meta.get_field("logo").storage.url
    boolss: dict = {}
    for login, name in Bool.objects.filter(audience=a, state=Bool.State.ACCEPTED).values_list("user__username", "name"):
        boolss.setdefault(login.lower(), []).append(name)
    grants = dict(a.grants.values_list("username", "level")) if manager else {}
    rows = []
    for login in logins:
        e, s = people.get(login), settings.get(login)
        hidden = bool(s and s.hidden)
        if not manager and (e is None or hidden):
            continue
        row = {
            "username": login,
            "name": e["name"] if e else login,
            "full_name": f"{e['first_name']} {e['last_name']}".strip() if e else "",
            "fams": e["fams"] if e else "", "proms": e["proms"] if e else "",
            "avatar": url(avatars[login]) if login in avatars else None,
            "zident": login in zidents,
            "title": (s.title if s else "") or " · ".join(boolss.get(login, [])),
        }
        if manager:
            row |= {"custom_title": s.title if s else "", "hidden": hidden, "listed": e is not None,
                    "level": grants.get(login, 0)}
        rows.append(row)
    rows.sort(key=lambda r: (not r["zident"], not r["title"], r["name"].casefold()))
    return rows


def _get(key) -> Audience:
    a = Audience.objects.filter(key=key, kind=Audience.Kind.GROUP, active=True).first()
    if a is None:
        raise Http404
    return a


def _page_json(request, a) -> dict:
    rights = rights_for(request.user)
    page = AssociationPage.objects.filter(audience=a).first()
    manager = rights.manages(a)
    shown = bool(page and page.published) or manager
    data = _head(request, a, page, rights, bool(page) and shown)
    for field in ("about", "when", "join"):
        data[field] = getattr(page, field) if page and shown else ""
    data["cover"] = _url(request, page.cover) if page and shown else None
    data["group"] = a.value if manager else ""
    data["members"] = _members(a, manager) if shown else []
    login = request.user.get_username().lower()
    mine = a.member_settings.filter(username=login).first()
    data["me_hidden"] = bool(mine and mine.hidden)
    return data


def _text(data, field, limit) -> str:
    value = str(data[field] or "").replace("\r\n", "\n").strip()
    if len(value) > limit:
        raise ValidationError({"detail": f"{limit} caractères au plus."})
    if any(not (c.isprintable() or c in "\n") for c in value) or (field != "about" and "\n" in value):
        raise ValidationError({"detail": "Caractères non acceptés."})
    return value


@api_view(["GET", "PATCH"])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def detail(request, key):
    _check_terms(request.user)
    a = _get(key)
    if request.method == "PATCH":
        if not rights_for(request.user).manages(a):
            raise PermissionDenied("Seuls les Zidents de la boquette modifient sa page.")
        _save(request, a)
    return Response(_page_json(request, a))


def _save(request, a):
    from accounts.roles import display_name

    page = AssociationPage.objects.filter(audience=a).first() or AssociationPage(audience=a)
    was_published = page.published
    for field, limit in TEXTS.items():
        if field in request.data:
            setattr(page, field, _text(request.data, field, limit))
    if "published" in request.data:
        page.published = str(request.data["published"]).lower() in ("true", "1")
    old = []
    for field, square in (("logo", LOGO_PX), ("cover", None)):
        current = getattr(page, field)
        photo = request.FILES.get(field)
        if photo is not None:
            try:
                images.check_size(photo)
                data, _, _ = images.compress(photo, square=square)
            except DjangoValidationError as e:
                raise ValidationError({"detail": e.messages[0]})
            finally:
                photo.close()
            old.append(current.name)
            current.save(images.new_basename(), ContentFile(data), save=False)
        elif str(request.data.get(f"remove_{field}", "")).lower() in ("true", "1"):
            old.append(current.name)
            setattr(page, field, "")
    if page.published and not (page.tagline or page.about):
        raise ValidationError({"detail": "Présente ta boquette en quelques mots avant de publier sa page."})
    page.updated_by = display_name(request.user)[:177]
    page.save()
    for name in filter(None, old):
        AssociationPage._meta.get_field("logo").storage.delete(name)
    verb = "a modifié" if page.published == was_published else "a publié" if page.published else "a retiré"
    log.add(request.user, f"{verb} la page de {a.label}")


@api_view(["PATCH"])
def member(request, key, username):
    """{title, hidden}. Un membre qui n'est pas Zident peut seulement se masquer ou se remontrer."""
    from .manage import _people, _who

    _check_terms(request.user)
    a = _get(key)
    login = username.strip().lower()
    manager = rights_for(request.user).manages(a)
    myself = login == request.user.get_username().lower()
    if not manager and (not myself or "title" in request.data):
        raise PermissionDenied("Seuls les Zidents de la boquette modifient sa page.")
    if login not in _logins(a):
        raise ValidationError({"detail": "Ce PG n'est pas dans le groupe de la boquette (géré dans niki)."})
    s = AssociationMember.objects.filter(audience=a, username=login).first() or AssociationMember(audience=a, username=login)
    if "title" in request.data:
        s.title = _text(request.data, "title", 46)
    if "hidden" in request.data:
        s.hidden = bool(request.data["hidden"])
    if s.title or s.hidden:
        s.save()
    elif s.pk:
        s.delete()
    if not myself:
        log.add(request.user, f"a réglé {_who(_people(), login)['name']} sur la page de {a.label}")
    return Response(_page_json(request, a))
