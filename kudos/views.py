import json
import logging
import time
from datetime import datetime
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core import signing
from django.core.cache import cache
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .models import Kudos, User
from .services import Problem, moderate, send


class Login(LoginView):
    def post(self, request, *args, **kwargs):
        key = "failed:" + request.META.get("REMOTE_ADDR", "unknown")
        if cache.get(key, 0) >= 10:
            return HttpResponse("Too many attempts. Try again in a minute.", status=429)
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            cache.add(key, 0, 60)
            cache.incr(key)
        return response


@never_cache
@login_required
def dashboard(request):
    return render(request, "dashboard.html")


def error(message, status):
    return JsonResponse({"code": status, "message": message}, status=status)


def csrf_failure(request, reason=""):
    return error("Refresh the page and try again.", 403)


@never_cache
def api(request, resource, pk=None):
    started = time.monotonic()
    trace = uuid4().hex
    log = logging.getLogger("kudos.api")
    try:
        if not request.user.is_authenticated:
            raise Problem("Sign in first.", 401)
        admin = resource == "moderation"
        if admin and not request.user.has_perm("kudos.moderate"):
            raise Problem("Moderator access required.", 403)
        if request.method == "GET" and pk is None:
            result = (
                directory(request) if resource == "colleagues" else feed(request, admin)
            )
            response = JsonResponse(result)
        elif request.method == "POST" and (pk is not None or resource == "kudos"):
            try:
                data = json.loads(request.body)
                json.dumps(data, ensure_ascii=False).encode()
                if not isinstance(data, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                raise Problem("Invalid JSON.")
            if admin:
                response = JsonResponse(
                    {"id": pk, "status": moderate(request.user, pk, data)}
                )
            else:
                post_id, status = send(request.user, data)
                response = JsonResponse({"id": post_id}, status=status)
        else:
            raise Problem("Method not allowed.", 405)
    except Problem as exc:
        response = error(str(exc), exc.status)
        if exc.retry:
            response["Retry-After"] = exc.retry
    except Exception as exc:
        log.error("request=%s exception=%s", trace, type(exc).__name__)
        response = error("Unexpected error. Try again.", 500)
    response["X-Request-ID"] = trace
    log.info(
        "request=%s route=%s status=%d duration_ms=%.1f",
        trace,
        resource,
        response.status_code,
        1000 * (time.monotonic() - started),
    )
    return response


def cursor(request, salt):
    value = request.GET.get("cursor")
    if value is not None:
        try:
            return signing.loads(value, salt=salt)
        except signing.BadSignature:
            raise Problem("Invalid cursor.")


def page(query, salt, key, serialize):
    items = list(query[:21])
    next_key = signing.dumps(key(items[19]), salt=salt) if len(items) > 20 else None
    return {"items": [serialize(item) for item in items[:20]], "next_cursor": next_key}


def directory(request):
    q = request.GET.get("q", "").strip()
    if "\x00" in q or len(q) > 150:
        raise Problem("Invalid search.")
    salt = "directory:" + q
    users = (
        User.objects.filter(is_active=True)
        .exclude(pk=request.user.pk)
        .filter(Q(first_name__istartswith=q) | Q(last_name__istartswith=q))
    )
    if position := cursor(request, salt):
        first, last, pk = position
        users = users.filter(
            Q(first_name__gt=first)
            | Q(first_name=first, last_name__gt=last)
            | Q(first_name=first, last_name=last, pk__gt=pk)
        )
    return page(
        users.order_by("first_name", "last_name", "pk"),
        salt,
        lambda u: [u.first_name, u.last_name, u.pk],
        lambda u: dict(id=u.pk, name=u.label, team=u.team),
    )


def feed(request, admin):
    status = request.GET.get("status", "visible") if admin else "visible"
    if status not in ("visible", "hidden"):
        raise Problem("Unknown status.")
    salt = "posts:" + status
    posts = Kudos.objects.filter(
        is_visible=status == "visible", deleted_at=None
    ).select_related("sender", "recipient")
    if admin:
        posts = posts.prefetch_related("events")
    if position := cursor(request, salt):
        stamp, pk = position
        stamp = datetime.fromisoformat(stamp)
        posts = posts.filter(Q(created_at__lt=stamp) | Q(created_at=stamp, pk__lt=pk))

    def serialize(post):
        item = dict(
            id=post.pk,
            sender=post.sender.label,
            recipient=post.recipient.label,
            message=post.message,
            created_at=post.created_at,
        )
        if admin:
            item.update(
                status=status,
                events=[
                    dict(
                        id=e.pk,
                        action=e.action,
                        actor=e.moderated_by_id,
                        reason=e.reason_for_moderation,
                        time=e.moderated_at,
                    )
                    for e in sorted(post.events.all(), key=lambda e: e.pk)
                ],
            )
        return item

    return page(
        posts.order_by("-created_at", "-pk"),
        salt,
        lambda p: [p.created_at.isoformat(), p.pk],
        serialize,
    )
