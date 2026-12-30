from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.timezone import localtime

from home.models.events import (
    EVENT_TITLE_MAX_LENGTH,
    EventActionError,
    EventChangeRequest,
    EventTypes,
    SingleEvent,
    archive_event,
    find_overlapping_events,
    move_event_to_trash,
    overlap_message,
    page_shows_event_list,
    unpublish_event,
    validate_duration,
)

BERLIN = ZoneInfo("Europe/Berlin")

PENDING_MODERATION_MESSAGE = "Die Veranstaltung wartet auf Moderation und kann nur von den Prüfenden geändert werden."
NO_WORKFLOW_MESSAGE = (
    "Für diese Veranstaltung ist keine Moderation eingerichtet. "
    "Ohne Veröffentlichungsrechte kann die Änderung nicht vorgenommen werden."
)


def _ensure_no_overlap(start, duration_minutes, *, exclude_pk=None):
    conflicts = find_overlapping_events(start, duration_minutes, exclude_pk=exclude_pk)
    if conflicts:
        raise EventActionError(overlap_message(conflicts))


def _same_time_on_day(start_time, day: date):
    """The local time of day of start_time (Europe/Berlin), on the given date."""
    local_start = localtime(start_time)
    return datetime.combine(day, local_start.time(), tzinfo=local_start.tzinfo)


def _moderation_workflow(event):
    """The event's workflow, if it has at least one task. Without tasks, Wagtail publishes at once."""
    workflow = event.get_workflow()
    if workflow is None or not workflow.workflow_tasks.exists():
        return None
    return workflow


def can_request_moderation(event, user):
    """Whether this user can send a change for approval. The calendar uses this to show the actions."""
    permissions = event.permissions_for_user(user)
    return (
        permissions.can_edit() and permissions.can_submit_for_moderation() and _moderation_workflow(event) is not None
    )


def _request_moderation(event, user, *, action=None, start=None):
    """Save the change as a revision and start the moderation workflow. The change applies only after approval.

    The revision is built from the latest saved version, so unpublished edits are kept.
    """
    permissions = event.permissions_for_user(user)
    if not permissions.can_edit():
        raise PermissionDenied
    workflow = _moderation_workflow(event)
    if workflow is None:
        raise EventActionError(NO_WORKFLOW_MESSAGE)
    if not permissions.can_submit_for_moderation():
        raise EventActionError(PENDING_MODERATION_MESSAGE)

    revision_source = event.get_latest_revision_as_object()
    if start is not None:
        revision_source.start_time = start
        revision_source.update_title_and_slug()
    revision_source.save_revision(user=user)
    state = workflow.start(event, user)
    if action is not None:
        EventChangeRequest(workflow_state=state, action=action).save()


def move_event(event, day: date, user, *, confirmed=False):
    """Move an event to another day, keeping its start time of day and duration. The parent page never changes.

    A draft is saved directly. A live event is republished on the new day, but only
    after the editor confirmed it, because the public site changes at once. Users without publish
    rights request the move through moderation instead, and the live event stays as it is until approval.
    """
    # Work on the stored state: the caller's instance may be older than the last publish.
    event = SingleEvent.objects.get(pk=event.pk)
    permissions = event.permissions_for_user(user)
    if not permissions.can_edit():
        raise PermissionDenied
    if permissions.page_locked():
        raise EventActionError(PENDING_MODERATION_MESSAGE)
    if event.live and not confirmed:
        raise EventActionError("Die Veranstaltung ist veröffentlicht. Das Verschieben muss bestätigt werden.")

    start = _same_time_on_day(event.start_time, day)
    _ensure_no_overlap(start, event.duration_minutes, exclude_pk=event.pk)

    if event.live and not permissions.can_publish():
        _request_moderation(event, user, start=start)
        return SingleEvent.objects.get(pk=event.pk)

    event.start_time = start
    event.update_title_and_slug()
    if event.live:
        event.save_revision(user=user).publish(user=user)
    else:
        event.save()
        event.save_revision(user=user)
    return SingleEvent.objects.get(pk=event.pk)


def _fresh_event(event):
    return SingleEvent.objects.get(pk=event.pk)


def unpublish_event_or_request(event, user):
    """Unpublish directly with publish rights. Other editors request it, and it applies after approval."""
    event = _fresh_event(event)
    if event.permissions_for_user(user).can_unpublish():
        return unpublish_event(event, user)
    if not event.live:
        raise PermissionDenied
    _request_moderation(event, user, action=EventChangeRequest.UNPUBLISH)


def _archive_or_delete_event_or_request(event, user, *, action, direct):
    """Archive or trash directly with publish rights. Other editors can't move to the top-level pages,
    so they always request it. The request applies after approval."""
    event = _fresh_event(event)
    permissions = event.permissions_for_user(user)
    if permissions.page_locked():
        raise EventActionError(PENDING_MODERATION_MESSAGE)
    if permissions.can_publish():
        return direct(event, user)
    _request_moderation(event, user, action=action)


def archive_event_or_request(event, user):
    return _archive_or_delete_event_or_request(event, user, action=EventChangeRequest.ARCHIVE, direct=archive_event)


def delete_event_or_request(event, user):
    return _archive_or_delete_event_or_request(
        event, user, action=EventChangeRequest.DELETE, direct=move_event_to_trash
    )


def copy_event(event, day, user):
    """Copy an event to another day under the same parent, keeping time of day and duration.

    The copy is a draft and gets its own title, slug, and revision from its new start time.
    """
    event = SingleEvent.objects.get(pk=event.pk)
    if not event.permissions_for_user(user).can_copy():
        raise PermissionDenied
    parent = event.get_parent()
    if not parent.specific.permissions_for_user(user).can_add_subpage():
        raise PermissionDenied

    start = _same_time_on_day(event.start_time, day)
    _ensure_no_overlap(start, event.duration_minutes)

    copied = event.copy(
        to=parent,
        update_attrs={"start_time": start},
        keep_live=False,
        copy_revisions=False,
        user=user,
    )
    copied.save_revision(user=user)
    return SingleEvent.objects.get(pk=copied.pk)


def create_event(parent, *, event_type, event_title, day, start_time, duration_minutes, user):
    """Create a draft event under an EventPage, starting at the given Berlin wall-clock time.

    Raises ValueError for invalid input, PermissionDenied without rights, and EventActionError on overlap.
    """
    if not parent.permissions_for_user(user).can_add_subpage():
        raise PermissionDenied
    if not page_shows_event_list(parent):
        raise ValueError("Diese Seite zeigt keine Veranstaltungsliste an. Events können nur darunter angelegt werden.")
    if event_type not in EventTypes.values:
        raise ValueError("Ungültige Art der Veranstaltung.")
    event_title = event_title.strip()
    if event_type != EventTypes.OBSERVE and not event_title:
        raise ValueError("Titel ist erforderlich für diesen Veranstaltungstyp.")
    if len(event_title) > EVENT_TITLE_MAX_LENGTH:
        raise ValueError(f"Titel darf maximal {EVENT_TITLE_MAX_LENGTH} Zeichen lang sein.")
    try:
        validate_duration(duration_minutes)
    except ValidationError as error:
        raise ValueError(" ".join(error.messages)) from error

    start = datetime.combine(day, start_time, tzinfo=BERLIN)
    _ensure_no_overlap(start, duration_minutes)

    event = SingleEvent(
        event_type=event_type,
        event_title=event_title,
        start_time=start,
        duration_minutes=duration_minutes,
        live=False,
    )
    parent.add_child(instance=event)
    event.save_revision(user=user)
    return SingleEvent.objects.get(pk=event.pk)
