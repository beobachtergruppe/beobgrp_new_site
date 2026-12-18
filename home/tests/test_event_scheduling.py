from datetime import datetime
from secrets import token_hex
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.test import TestCase
from wagtail.models import Page, Site

from home.models import EventPage, EventTypes, SingleEvent
from home.models.events import DurationHoursMinutesField, find_overlapping_events
from home.models.home_page import HomePage

BERLIN = ZoneInfo("Europe/Berlin")


class EventSchedulingTests(TestCase):
    def setUp(self):
        root = Page.get_first_root_node()
        self.homepage = root.add_child(instance=HomePage(title="Home", slug=f"home-{token_hex(4)}", body=[]))
        Site.objects.filter(is_default_site=True).update(is_default_site=False)
        Site.objects.create(hostname="calendar.test", root_page=self.homepage, is_default_site=True)
        self.event_page = self.homepage.add_child(instance=EventPage(title="Events", slug=f"events-{token_hex(4)}"))

    def make_event(self, start, duration=120, parent=None, live=False):
        event = (parent or self.event_page).add_child(
            instance=SingleEvent(
                title="Beobachtungsabend",
                slug=f"event-{token_hex(6)}",
                event_type=EventTypes.OBSERVE,
                start_time=start,
                duration_minutes=duration,
            )
        )
        if live:
            event.save_revision().publish()
        return event

    def test_touching_events_are_allowed_and_overlapping_events_are_rejected(self):
        self.make_event(datetime(2030, 5, 10, 10, 0, tzinfo=BERLIN))

        touching = SingleEvent(
            title="x",
            slug="touching",
            event_type=EventTypes.OBSERVE,
            start_time=datetime(2030, 5, 10, 12, 0, tzinfo=BERLIN),
            duration_minutes=120,
        )
        touching.clean()

        overlapping = SingleEvent(
            title="x",
            slug="overlapping",
            event_type=EventTypes.OBSERVE,
            start_time=datetime(2030, 5, 10, 11, 0, tzinfo=BERLIN),
            duration_minutes=120,
        )
        with self.assertRaises(ValidationError) as context:
            overlapping.clean()
        self.assertIn("start_time", context.exception.message_dict)

    def test_event_does_not_conflict_with_itself(self):
        event = self.make_event(datetime(2030, 5, 10, 10, 0, tzinfo=BERLIN))
        event.clean()

    def test_events_outside_the_default_site_are_ignored(self):
        outside_page = Page.get_first_root_node().add_child(
            instance=EventPage(title="Archiv", slug=f"archiv-{token_hex(4)}")
        )
        self.make_event(datetime(2030, 5, 10, 10, 0, tzinfo=BERLIN), parent=outside_page)

        self.assertEqual(find_overlapping_events(datetime(2030, 5, 10, 11, 0, tzinfo=BERLIN), 60), [])

    def test_duration_must_be_a_15_minute_step_between_15_and_1440(self):
        for duration in (10, 100, 1500):
            with self.subTest(duration=duration):
                event = SingleEvent(
                    title="x",
                    slug="duration",
                    event_type=EventTypes.OBSERVE,
                    start_time=datetime(2030, 5, 10, 10, 0, tzinfo=BERLIN),
                    duration_minutes=duration,
                )
                with self.assertRaises(ValidationError) as context:
                    event.full_clean(exclude=["slug"])
                self.assertIn("duration_minutes", context.exception.message_dict)

    def test_only_live_events_block_publishing(self):
        start = datetime(2030, 5, 10, 10, 0, tzinfo=BERLIN)
        draft = self.make_event(start)
        self.assertEqual(find_overlapping_events(start, 120, exclude_pk=draft.pk, live_only=True), [])

        cancelled = self.make_event(datetime(2030, 5, 10, 14, 0, tzinfo=BERLIN), live=False)
        cancelled.cancelled = True
        cancelled.save_revision().publish()
        conflicts = find_overlapping_events(datetime(2030, 5, 10, 13, 0, tzinfo=BERLIN), 120, live_only=True)
        self.assertEqual(conflicts, [cancelled])

    def test_duration_field_converts_between_hours_and_minutes(self):
        field = DurationHoursMinutesField(required=True)

        self.assertEqual(field.prepare_value(120), "02:00")
        self.assertEqual(field.clean("01:30"), 90)
        for invalid in ("1:30", "01:60", "25:00", "abc"):
            with self.subTest(value=invalid), self.assertRaises(ValidationError):
                field.clean(invalid)
