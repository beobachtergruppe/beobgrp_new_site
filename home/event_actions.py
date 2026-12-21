from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.timezone import localtime

from home.models.events import (
    EVENT_TITLE_MAX_LENGTH,
    EventTypes,
    SingleEvent,
    find_overlapping_events,
    overlap_message,
    page_shows_event_list,
    validate_duration,
)

BERLIN = ZoneInfo("Europe/Berlin")


class EventActionError(Exception):
    """A rule prevents the requested action. The message is shown to the user."""


def _ensure_no_overlap(start, duration_minutes, *, exclude_pk=None):
    conflicts = find_overlapping_events(start, duration_minutes, exclude_pk=exclude_pk)
    if conflicts:
        raise EventActionError(overlap_message(conflicts))


def _same_time_on_day(start_time, day: date):
    """The local time of day of start_time (Europe/Berlin), on the given date."""
    local_start = localtime(start_time)
    return datetime.combine(day, local_start.time(), tzinfo=local_start.tzinfo)


def move_event(event, day: date, user, *, confirmed=False):
    """Move an event to another day, keeping its start time of day and duration. The parent page never changes.

    A draft is saved directly. A live event is republished on the new day, but only
    after the editor confirmed it, because the public site changes at once.
    """
    # Work on the stored state: the caller's instance may be older than the last publish.
    event = SingleEvent.objects.get(pk=event.pk)
    permissions = event.permissions_for_user(user)
    if not permissions.can_edit():
        raise PermissionDenied
    if event.live:
        if not permissions.can_publish():
            raise PermissionDenied
        if not confirmed:
            raise EventActionError("Die Veranstaltung ist veröffentlicht. Das Verschieben muss bestätigt werden.")

    start = _same_time_on_day(event.start_time, day)
    _ensure_no_overlap(start, event.duration_minutes, exclude_pk=event.pk)

    event.start_time = start
    event.update_title_and_slug()
    if event.live:
        event.save_revision(user=user).publish(user=user)
    else:
        event.save()
        event.save_revision(user=user)
    return SingleEvent.objects.get(pk=event.pk)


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
