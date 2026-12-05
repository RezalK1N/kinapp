from datetime import datetime, time, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import lise


def _day(value, name):
    d = parse_date(value or "")
    if d is None:
        raise ValidationError({name: "Date attendue au format AAAA-MM-JJ."})
    return timezone.make_aware(datetime.combine(d, time.min))


@api_view(["GET"])
def edt(request):
    """Cours Lise du PG connecté, qui chevauchent la période ?from=&to= (to inclus).

    Uniquement l'identifiant Lise de SON profil : l'API ne lit jamais celui d'un autre.
    Toujours 200 : `available = false` et `reason` (`no_id`, `not_configured`,
    `unreachable`) si rien n'est lisible ; `stale = true` si Lise ne répond pas et
    qu'on montre la dernière copie connue. `has_courses` dit si le flux contient au
    moins un cours (sinon l'identifiant est sans doute faux).
    """
    start = _day(request.query_params.get("from"), "from")
    end = _day(request.query_params.get("to"), "to") + timedelta(days=1)
    if end <= start or end - start > timedelta(days=62):
        raise ValidationError({"to": "Période de 62 jours maximum, après « from »."})

    profile = getattr(request.user, "profile", None)
    lise_id = profile.lise_id if profile else ""
    if not lise_id:
        return Response({"available": False, "reason": "no_id", "stale": False, "updated_at": None,
                         "has_courses": False, "events": []})

    data = lise.get_events(lise_id)
    events = [ev for ev in data["events"] if lise.overlaps(ev, start, end)]
    return Response({**data, "has_courses": bool(data["events"]), "events": events})
