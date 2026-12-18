from datetime import timedelta

from django.http import HttpResponseBadRequest, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, localtime, make_aware
from wagtail.admin.auth import require_admin_access
from wagtail.models import Site

from home.models.events import DURATION_MAX_MINUTES, events_on_default_site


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
        "canEdit": event.permissions_for_user(user).can_edit(),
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
