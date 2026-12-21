import json
from datetime import date, time, timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import F
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, localtime, make_aware
from django.views.decorators.http import require_POST
from wagtail.admin.auth import require_admin_access
from wagtail.models import Site

from home.event_actions import EventActionError, copy_event, create_event, move_event
from home.models import EventPage
from home.models.events import (
    DURATION_MAX_MINUTES,
    EventTypes,
    archive_event,
    events_on_default_site,
    move_event_to_trash,
    page_shows_event_list,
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
            "event_type_choices": EventTypes.choices,
        },
    )


def _parse_range_bound(value):
    try:
        parsed = parse_datetime(value or "")
    except ValueError:
        # Well-formed but impossible values, such as 31 February, raise ValueError.
        return None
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


def _json_payload(request):
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError as error:
        raise ValueError("Ungültige Anfrage.") from error
    if not isinstance(payload, dict):
        raise ValueError("Ungültige Anfrage.")
    return payload


def _perform_action(event, action, request):
    """Run an action. Invalid input raises ValueError, rule violations raise EventActionError."""
    payload = _json_payload(request)

    if action == "move":
        try:
            day = date.fromisoformat(str(payload.get("date", "")))
        except ValueError as error:
            raise ValueError("Ungültiges Datum.") from error
        move_event(event, day, request.user, confirmed=bool(payload.get("confirmed")))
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


def _default_site_event_pages():
    """Live event pages under the default site: the only places the calendar creates events."""
    site = Site.objects.filter(is_default_site=True).select_related("root_page").first()
    if site is None:
        return EventPage.objects.none()
    return EventPage.objects.descendant_of(site.root_page).live()


@require_admin_access
def event_calendar_parents(request):
    """Event pages the user may add events to, most recently updated first."""
    pages = _default_site_event_pages().order_by(
        F("latest_revision_created_at").desc(nulls_last=True), "-first_published_at"
    )
    allowed = [
        page
        for page in pages
        if page_shows_event_list(page) and page.permissions_for_user(request.user).can_add_subpage()
    ]
    return JsonResponse([{"id": page.pk, "title": page.title} for page in allowed], safe=False)


def _create_fields(payload):
    try:
        day = date.fromisoformat(str(payload.get("date", "")))
        start_time = time.fromisoformat(str(payload.get("time", "")))
        duration_minutes = int(payload.get("duration_minutes"))
    except (TypeError, ValueError) as error:
        raise ValueError("Datum, Uhrzeit oder Dauer sind ungültig.") from error
    return day, start_time, duration_minutes


@require_admin_access
@require_POST
def event_calendar_create(request):
    """Create a draft event from the calendar. Rule violations return JSON errors, as for the other actions."""
    try:
        payload = _json_payload(request)
        parent_id = payload.get("parent")
        parent = _default_site_event_pages().filter(pk=parent_id).first() if isinstance(parent_id, int) else None
        if parent is None:
            raise ValueError("Bitte wählen Sie eine übergeordnete Seite aus.")
        day, start_time, duration_minutes = _create_fields(payload)
        event = create_event(
            parent,
            event_type=str(payload.get("event_type", "")),
            event_title=str(payload.get("event_title", "")),
            day=day,
            start_time=start_time,
            duration_minutes=duration_minutes,
            user=request.user,
        )
    except ValueError as error:
        return _json_error(str(error), 400)
    except PermissionDenied:
        return _json_error("Dafür fehlt die Berechtigung.", 403)
    except EventActionError as error:
        return _json_error(str(error), 409)
    return JsonResponse({"id": event.pk, "editUrl": reverse("wagtailadmin_pages:edit", args=[event.pk])})
