import json
from datetime import date, timedelta

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, localtime, make_aware
from django.views.decorators.http import require_POST
from wagtail.admin.auth import require_admin_access
from wagtail.models import Site

from home.event_actions import EventActionError, copy_event, move_event
from home.models.events import (
    DURATION_MAX_MINUTES,
    archive_event,
    events_on_default_site,
    move_event_to_trash,
    unpublish_event,
)


@require_admin_access
def event_calendar(request):
    return TemplateResponse(
        request,
        "home/admin/event_calendar.html",
        {
            "events_url": reverse("event_calendar_events"),
            "has_default_site": Site.objects.filter(is_default_site=True).exists(),
        },
    )


def _parse_range_bound(value):
    parsed = parse_datetime(value or "")
    if parsed is None:
        return None
    return make_aware(parsed) if is_naive(parsed) else parsed


def _calendar_event_data(event, user):
    permissions = event.permissions_for_user(user)
    parent_permissions = event.get_parent().specific.permissions_for_user(user)
    end = event.start_time + timedelta(minutes=event.duration_minutes)
    return {
        "id": event.pk,
        "title": event.title,
        "eventTitle": event.event_title,
        "eventType": event.event_type,
        "start": localtime(event.start_time).isoformat(),
        "end": localtime(end).isoformat(),
        "live": event.live,
        "hasUnpublishedChanges": event.has_unpublished_changes,
        "cancelled": event.cancelled,
        "bookedOut": event.booked_out,
        "editUrl": reverse("wagtailadmin_pages:edit", args=[event.pk]),
        "canEdit": permissions.can_edit(),
        # A live event is only moved, unpublished, or archived with publish rights.
        "canMove": permissions.can_edit() and (not event.live or permissions.can_publish()),
        "canCopy": permissions.can_copy() and parent_permissions.can_add_subpage(),
        "canUnpublish": event.live and permissions.can_unpublish(),
        # Archiving and deleting both move the event out of the site, so they need the same rights.
        "canArchive": permissions.can_move() and (not event.live or permissions.can_unpublish()),
    }


@require_admin_access
def event_calendar_events(request):
    """Events on the default site that overlap the requested range, as used by the calendar."""
    range_start = _parse_range_bound(request.GET.get("start"))
    range_end = _parse_range_bound(request.GET.get("end"))
    if range_start is None or range_end is None or range_end <= range_start:
        return HttpResponseBadRequest("Ungültiger Zeitraum.")

    candidates = events_on_default_site().filter(
        start_time__gt=range_start - timedelta(minutes=DURATION_MAX_MINUTES),
        start_time__lt=range_end,
    )
    events = [
        event
        for event in candidates.order_by("start_time")
        if event.start_time + timedelta(minutes=event.duration_minutes) > range_start
    ]
    return JsonResponse([_calendar_event_data(event, request.user) for event in events], safe=False)


EVENT_ACTIONS = {
    "unpublish": unpublish_event,
    "archive": archive_event,
    "delete": move_event_to_trash,
}


def _json_error(message, status):
    return JsonResponse({"error": message}, status=status)


def _perform_action(event, action, request):
    """Run an action. Invalid input raises ValueError, rule violations raise EventActionError."""
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError as error:
        raise ValueError("Ungültige Anfrage.") from error
    if not isinstance(payload, dict):
        raise ValueError("Ungültige Anfrage.")

    if action == "move":
        start = _parse_range_bound(payload.get("start"))
        if start is None:
            raise ValueError("Ungültiger Starttermin.")
        move_event(event, start, request.user, confirmed=bool(payload.get("confirmed")))
    elif action == "copy":
        try:
            day = date.fromisoformat(str(payload.get("date", "")))
        except ValueError as error:
            raise ValueError("Ungültiges Datum.") from error
        copy_event(event, day, request.user)
    else:
        EVENT_ACTIONS[action](event, request.user)


@require_admin_access
@require_POST
def event_calendar_action(request, pk, action):
    """Run one calendar action on an event on the default site. Rule violations return JSON errors."""
    if action not in {"move", "copy", *EVENT_ACTIONS}:
        raise Http404
    event = events_on_default_site().filter(pk=pk).first()
    if event is None:
        raise Http404

    try:
        _perform_action(event, action, request)
    except ValueError as error:
        return _json_error(str(error), 400)
    except PermissionDenied:
        return _json_error("Dafür fehlt die Berechtigung.", 403)
    except EventActionError as error:
        return _json_error(str(error), 409)
    return JsonResponse({"ok": True})
