"""Notifications des sondages (envoi : `notifs/push.py`).

Aux PG visés : seulement si Com int a accepté (`Survey.notify`), une fois, quand le sondage est en
ligne. Aux valideurs : un sondage les attend. À l'auteur : la réponse donnée."""
import logging

from django.utils import timezone

from accounts.models import Profile
from content.models import Status
from notifs import push

from . import rules
from .models import Survey

log = logging.getLogger(__name__)
_related = Survey.objects.select_related("author__profile").prefetch_related("audiences")


def schedule(survey):
    """À appeler après chaque changement d'état : n'envoie que ce qui est accepté et pas encore parti."""
    if survey.status == Status.PUBLISHED and survey.notify == Survey.Notify.ACCEPTED and not survey.notified_at:
        push._later(_deliver, survey.pk)


def _deliver(pk):
    now = timezone.now()
    ready = Survey.objects.filter(pk=pk, status=Status.PUBLISHED, notify=Survey.Notify.ACCEPTED,
                                  notified_at__isnull=True, closes_at__gt=now)
    if not ready.update(notified_at=now):  # déjà envoyée, retirée ou terminé entre-temps
        return
    survey = _related.get(pk=pk)
    if not survey.everyone and not survey.audiences.all():
        return
    done = set(survey.responses.values_list("who", flat=True))
    subs = [s for s in push.recipients(survey, pinned=False)
            if rules.key_for(survey, rules.login_of(s.user)) not in done]
    who = push.author_line(survey.author)
    closing = timezone.localtime(survey.closes_at)
    counts = push.send(subs, {
        "title": f"📊 [{survey.title}]",
        "body": f"{who}\nSondage ouvert jusqu'au {rules.day_label(closing.date())} {closing:%H:%M}".strip(),
        "url": f"/sondages/{pk}",
        "tag": f"sondage-{pk}",
        "important": False,
    })
    log.info("sondage %s : %s", pk, counts)


def schedule_review(survey):
    push._later(_deliver_review, survey.pk)


def _deliver_review(pk):
    from django.contrib.auth import get_user_model

    from content import audiences as A
    from content.models import Audience, PublishRole
    from content.rights import Rights, short_name
    from notifs.models import PushSubscription

    survey = _related.filter(pk=pk).first()
    if survey is None:
        return
    users = get_user_model().objects.filter(pk__in=PushSubscription.objects.values("user_id")).select_related("profile")
    roles = list(PublishRole.objects.filter(active=True).prefetch_related("rights"))
    channels, groups = list(Audience.objects.all()), A.ldap_groups()
    reviewers = [u for u in users if rules.to_decide(Rights(u, roles, channels, groups), survey)]
    push.send(push._subs_of(reviewers), {
        "title": f"📝 Sondage à valider : [{survey.title}]",
        "body": f"Proposé par {short_name(survey.author)}",
        "url": f"/sondages/{pk}",
        "tag": f"sondage-review-{pk}",
        "important": False,
    })


def schedule_decision(survey, title: str, text: str):
    push._later(_deliver_decision, survey.pk, title, text)


def _deliver_decision(pk, title, text):
    survey = Survey.objects.filter(pk=pk).first()
    if survey is None or survey.author_id is None:
        return
    if Profile.objects.filter(user_id=survey.author_id, notif_level=Profile.NOTIF_NONE).exists():
        return
    push.send(push._subs_of([survey.author_id]), {
        "title": f"{title} [{survey.title}]", "body": text, "url": f"/sondages/{pk}",
        "tag": f"sondage-decision-{pk}", "important": False,
    })
