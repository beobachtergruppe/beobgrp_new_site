import json
from datetime import date, time, timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, localtime, make_aware
from django.views.decorators.http import require_POST
from wagtail.admin.auth import require_admin_access
from wagtail.models import Site, WorkflowState

from home.event_actions import (
    EventActionError,
    archive_event_or_request,
    can_request_moderation,
    copy_event,
    create_event,
    delete_event_or_request,
    move_event,
    unpublish_event_or_request,
)
from home.models import EventPage
from home.models.events import (
    DURATION_MAX_MINUTES,
    EventTypes,
    events_on_default_site,
    page_shows_event_list,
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


def _calendar_view(event):
    """The pending moderation state of an event, and the version the calendar shows.

    A change waiting for moderation is shown at its requested time, so the calendar uses the latest revision.
    """
    state = event.workflow_states.filter(status=WorkflowState.STATUS_IN_PROGRESS).first()
    shown = event.get_latest_revision_as_object() if state is not None else event
    return state, shown


def _pending_request(event, state, shown):
    if state is None:
        return None
    change = getattr(state, "event_change_request", None)
    if change is not None:
        kind = change.action
    elif shown.start_time != event.start_time:
        kind = "move"
    else:
        kind = "edit"
    return {"kind": kind, "originalStart": localtime(event.start_time).isoformat()}


def _calendar_event_data(event, user, state, shown):
    permissions = event.permissions_for_user(user)
    parent_permissions = event.get_parent().specific.permissions_for_user(user)
    end = shown.start_time + timedelta(minutes=shown.duration_minutes)
    locked = permissions.page_locked()
    # Users without publish rights send these changes to moderation. Their buttons are shown only when that is possible.
    can_request = can_request_moderation(event, user)
    return {
        "id": event.pk,
        "title": shown.title,
        "eventTitle": shown.event_title,
        "eventType": shown.event_type,
        "start": localtime(shown.start_time).isoformat(),
        "end": localtime(end).isoformat(),
        "live": event.live,
        "hasUnpublishedChanges": event.has_unpublished_changes,
        "cancelled": shown.cancelled,
        "bookedOut": shown.booked_out,
        "pendingRequest": _pending_request(event, state, shown),
        "editUrl": reverse("wagtailadmin_pages:edit", args=[event.pk]),
        "canEdit": permissions.can_edit(),
        # A page locked by moderation can only be changed by its reviewers.
        "canMove": permissions.can_edit()
        and not locked
        and (not event.live or permissions.can_publish() or can_request),
        "canCopy": permissions.can_copy() and parent_permissions.can_add_subpage(),
        "canUnpublish": event.live and (permissions.can_unpublish() or can_request),
        # Archiving and deleting both move the event out of the site. Users without publish rights can't
        # move it to the top-level pages, so they always request it.
        "canArchive": not locked
        and (
            (permissions.can_publish() and permissions.can_move() and (not event.live or permissions.can_unpublish()))
            or can_request
        ),
        "needsModeration": not permissions.can_publish(),
        "awaitingModeration": state is not None,
    }


@require_admin_access
def event_calendar_events(request):
    """Events on the default site that overlap the requested range, as used by the calendar."""
    range_start = _parse_range_bound(request.GET.get("start"))
    range_end = _parse_range_bound(request.GET.get("end"))
    if range_start is None or range_end is None or range_end <= range_start:
        return HttpResponseBadRequest("Ungültiger Zeitraum.")

    # Events with a waiting change are included wherever they are stored: the calendar shows them at the requested time.
    pending_ids = [
        int(object_id)
        for object_id in WorkflowState.objects.filter(status=WorkflowState.STATUS_IN_PROGRESS).values_list(
            "object_id", flat=True
        )
    ]
    candidates = events_on_default_site().filter(
        Q(
            start_time__gt=range_start - timedelta(minutes=DURATION_MAX_MINUTES),
            start_time__lt=range_end,
        )
        | Q(pk__in=pending_ids)
    )
    views = []
    for event in candidates:
        state, shown = _calendar_view(event)
        shown_end = shown.start_time + timedelta(minutes=shown.duration_minutes)
        if shown.start_time < range_end and shown_end > range_start:
            views.append((shown.start_time, event, state, shown))
    views.sort(key=lambda view: view[0])
    return JsonResponse(
        [_calendar_event_data(event, request.user, state, shown) for _, event, state, shown in views],
        safe=False,
    )


EVENT_ACTIONS = {
    "unpublish": unpublish_event_or_request,
    "archive": archive_event_or_request,
    "delete": delete_event_or_request,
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
