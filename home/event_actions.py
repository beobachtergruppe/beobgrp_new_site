from datetime import date, datetime

from django.core.exceptions import PermissionDenied
from django.utils.timezone import localtime

from home.models.events import SingleEvent, find_overlapping_events, overlap_message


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


def move_event(event, start, user, *, confirmed=False):
    """Move an event to a new start time and keep its duration.

    A draft is saved directly. A live event is republished at the new time, but only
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
