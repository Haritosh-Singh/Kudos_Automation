from datetime import timedelta
from math import ceil
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from .models import Kudos, ModerationEvent, User


class Problem(Exception):
    def __init__(self, message, status=400, retry=None):
        super().__init__(message)
        self.status = status
        self.retry = retry


def clean(value, limit):
    if (
        not isinstance(value, str)
        or not 0 < len(value.strip()) <= limit
        or "\x00" in value
    ):
        raise Problem(f"Enter between 1 and {limit} characters.")
    return value.strip()


def valid_id(value):
    return type(value) is int and 0 < value < 2**63


@transaction.atomic
def send(user, data):
    recipient = data.get("recipient_id")
    message = clean(data.get("message"), 500)
    try:
        key = UUID(str(data.get("request_id")))
    except ValueError:
        raise Problem("Invalid request ID.")
    if not valid_id(recipient) or recipient == user.pk:
        raise Problem("Select another employee.")

    # FOR NO KEY UPDATE serializes senders without blocking incoming FK references.
    User.objects.select_for_update(no_key=True).get(pk=user.pk)
    prior = user.sent.filter(request_id=key).first()
    if prior:
        if (prior.recipient_id, prior.message) != (recipient, message):
            raise Problem("Request ID already used.", 409)
        return prior.pk, 200
    if not User.objects.filter(pk=recipient, is_active=True).exists():
        raise Problem("Colleague unavailable.", 404)
    now = timezone.now()
    recent = list(
        user.sent.filter(created_at__gt=now - timedelta(seconds=60)).order_by(
            "-created_at"
        )[:5]
    )
    if any(p.recipient_id == recipient and p.message == message for p in recent):
        raise Problem("Already sent in the last minute.", 409)
    if len(recent) == 5:
        wait = ceil(60 - (now - recent[-1].created_at).total_seconds())
        raise Problem(f"Try again in {wait} seconds.", 429, wait)
    post = user.sent.create(recipient_id=recipient, message=message, request_id=key)
    return post.pk, 201


@transaction.atomic
def moderate(user, pk, data):
    if not user.has_perm("kudos.moderate"):
        raise Problem("Moderator access required.", 403)
    post = (
        Kudos.objects.select_for_update().filter(pk=pk).first()
        if valid_id(pk)
        else None
    )
    if not post:
        raise Problem("Post not found.", 404)
    reason = clean(data.get("reason"), 250)
    action = data.get("action")
    if action not in ("hide", "restore", "delete"):
        raise Problem("Unknown action.")
    last = post.events.order_by("-pk").values_list("pk", flat=True).first()
    expected = data.get("expected_event_id", "missing")
    if (
        (expected is not None and not valid_id(expected))
        or expected != last
        or post.deleted_at
    ):
        raise Problem("Post changed. Refresh before retrying.", 409)
    if action != "delete" and post.is_visible != (action == "hide"):
        raise Problem("Invalid transition.", 409)
    post.is_visible = action == "restore"
    if action == "delete":
        post.message = None
        post.deleted_at = timezone.now()
    post.save()
    ModerationEvent.objects.create(
        kudos=post, moderated_by=user, action=action, reason_for_moderation=reason
    )
    return (
        "deleted" if post.deleted_at else ("visible" if post.is_visible else "hidden")
    )
