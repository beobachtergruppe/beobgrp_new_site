"""
Simplified tests for EventPage and SingleEvent models
"""

import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

from django.core.exceptions import ValidationError
from django.forms import modelform_factory
from django.test import TestCase
from django.utils.timezone import make_aware
from django.utils.translation import override
from wagtail.rich_text import RichText

from home.models import EventPage, EventTypes, SingleEvent
from home.models.events import SingleEventForm, _get_rich_text_plain_text


class EventPageSimpleTests(TestCase):
    """Basic tests for EventPage model."""

    def test_event_page_exists(self):
        """Test that EventPage model can be instantiated."""
        event_page = EventPage(
            title="Events",
            slug="events",
        )
        self.assertEqual(event_page.title, "Events")

    def test_event_page_subpage_types(self):
        """Test that EventPage allows SingleEvent as child."""
        self.assertIn("home.SingleEvent", EventPage.subpage_types)

    def test_event_page_has_body_field(self):
        """Test that EventPage has body StreamField."""
        event_page = EventPage()
        self.assertTrue(hasattr(event_page, "body"))


class SingleEventSimpleTests(TestCase):
    """Basic tests for SingleEvent model."""

    def test_single_event_exists(self):
        """Test that SingleEvent model can be instantiated."""
        now = make_aware(datetime.now())
        event = SingleEvent(
            title="Test Event Talk",
            slug="test-event-talk",
            event_title="Test Event",
            start_time=now,
            event_type=EventTypes.TALK,
            referent="Test Speaker",
            abstract=RichText("Test abstract"),
        )
        self.assertEqual(event.event_title, "Test Event")

    def test_event_types_available(self):
        """Test that all event types are defined."""
        self.assertEqual(EventTypes.TALK, "Vortrag")
        self.assertEqual(EventTypes.HYBRID, "Hybride Vortrag")
        self.assertEqual(EventTypes.ONLINE, "Online Vortrag")
        self.assertEqual(EventTypes.OBSERVE, "Beobachtungsabend")
        self.assertEqual(EventTypes.EXCURSION, "Ausflug")

    def test_reservation_required_for_talks(self):
        """Test that talks require reservation."""
        now = make_aware(datetime.now())
        event = SingleEvent(
            title="Test Talk",
            slug="test-talk",
            event_title="Test Talk",
            start_time=now + timedelta(days=7),
            event_type=EventTypes.TALK,
            referent="Speaker",
            abstract=RichText("Abstract"),
            needs_reservation=True,
        )
        self.assertTrue(event.needs_reservation)

    def test_reservation_email_formats_weekday_in_german(self):
        start_time = make_aware(datetime(2026, 12, 16, 19, 30))
        event = SingleEvent(
            start_time=start_time,
            event_type=EventTypes.TALK,
            event_title="Test Vortrag",
            referent="Test speaker",
            abstract=RichText("Test abstract"),
        )

        with override("de-de"):
            query = parse_qs(urlparse(event.reservation_mailto_link).query)

        self.assertIn("Mittwoch, den 16.12.26", query["body"][0])

    def test_event_has_required_fields(self):
        """Test that SingleEvent has all required fields."""
        event = SingleEvent()
        self.assertTrue(hasattr(event, "event_title"))
        self.assertTrue(hasattr(event, "start_time"))
        self.assertTrue(hasattr(event, "event_type"))
        self.assertTrue(hasattr(event, "referent"))
        self.assertTrue(hasattr(event, "abstract"))
        self.assertTrue(hasattr(event, "needs_reservation"))
        self.assertTrue(hasattr(event, "cancelled"))
        self.assertTrue(hasattr(event, "booked_out"))

    def test_first_reservation_date(self):
        """Test that first_reservation_date is 4 weeks before start_time."""
        # Create a date 10 weeks in the future
        start_time = make_aware(datetime.now() + timedelta(weeks=10))
        event = SingleEvent(
            title="Test Event",
            slug="test-event",
            event_title="Test Event",
            start_time=start_time,
            event_type=EventTypes.TALK,
            referent="Speaker",
            abstract=RichText("Abstract"),
        )

        # first_reservation_date should be 4 weeks before start_time
        expected_date = (start_time.date()) - timedelta(weeks=4)
        self.assertEqual(event.first_reservation_date, expected_date)

    def test_rich_text_plain_text_length_ignores_markup(self):
        """Test that rich text length checks are based on visible text."""
        rich_text = "<p>" + ("a" * 576) + "</p>"

        plain_text = _get_rich_text_plain_text(rich_text)

        self.assertEqual(len(rich_text), 583)
        self.assertEqual(len(plain_text), 576)

    def test_rich_text_plain_text_treats_markup_only_as_empty(self):
        """Test that markup-only rich text does not count as content."""
        self.assertEqual(_get_rich_text_plain_text("<p><br></p>"), "")

    def test_overlong_title_and_missing_start_time_are_form_errors(self):
        """Invalid form values should not make model cleaning raise ValueError."""
        form_class = modelform_factory(
            SingleEvent,
            form=SingleEventForm,
            fields=("event_type", "start_time", "event_title", "referent", "abstract"),
        )
        form = form_class(
            data={
                "event_type": EventTypes.TALK,
                "start_time": "",
                "event_title": "a" * 81,
                "referent": "Speaker",
                "abstract": json.dumps(
                    {
                        "blocks": [
                            {
                                "key": "1",
                                "text": "Abstract",
                                "type": "unstyled",
                                "depth": 0,
                                "inlineStyleRanges": [],
                                "entityRanges": [],
                                "data": {},
                            }
                        ],
                        "entityMap": {},
                    }
                ),
            },
            instance=SingleEvent(),
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors["event_title"],
            [f"Titel darf maximal {80} Zeichen lang sein."],
        )
        self.assertIn("start_time", form.errors)

    def test_invalid_observation_start_time_is_a_form_error(self):
        form_class = modelform_factory(
            SingleEvent,
            form=SingleEventForm,
            fields=("event_type", "start_time", "event_title", "referent", "abstract"),
        )
        form = form_class(
            data={
                "event_type": EventTypes.OBSERVE,
                "start_time": "not-a-date",
                "event_title": "",
                "referent": "",
                "abstract": json.dumps(
                    {
                        "blocks": [
                            {
                                "key": "1",
                                "text": "Observation",
                                "type": "unstyled",
                                "depth": 0,
                                "inlineStyleRanges": [],
                                "entityRanges": [],
                                "data": {},
                            }
                        ],
                        "entityMap": {},
                    }
                ),
            },
            instance=SingleEvent(),
        )

        self.assertFalse(form.is_valid())
        self.assertIn("start_time", form.errors)

    def test_overlong_abstract_is_a_form_error(self):
        """Abstract length is checked against visible text, without truncating it."""
        form_class = modelform_factory(
            SingleEvent,
            form=SingleEventForm,
            fields=("event_type", "start_time", "event_title", "referent", "abstract"),
        )
        form = form_class(
            data={
                "event_type": EventTypes.TALK,
                "start_time": "",
                "event_title": "Test event",
                "referent": "Speaker",
                "abstract": json.dumps(
                    {
                        "blocks": [
                            {
                                "key": "1",
                                "text": "a" * 601,
                                "type": "unstyled",
                                "depth": 0,
                                "inlineStyleRanges": [],
                                "entityRanges": [],
                                "data": {},
                            }
                        ],
                        "entityMap": {},
                    }
                ),
            },
            instance=SingleEvent(),
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors["abstract"],
            ["Zusammenfassung darf maximal 600 Zeichen lang sein."],
        )
        self.assertIn("start_time", form.errors)

    def test_abstract_length_limit_ignores_formatting(self):
        """Rich-text formatting does not count towards the abstract limit."""
        form_class = modelform_factory(
            SingleEvent,
            form=SingleEventForm,
            fields=("event_type", "start_time", "event_title", "referent", "abstract"),
        )
        text = "a" * 600
        form = form_class(
            data={
                "event_type": EventTypes.TALK,
                "start_time": "",
                "event_title": "Test event",
                "referent": "Speaker",
                "abstract": json.dumps(
                    {
                        "blocks": [
                            {
                                "key": "1",
                                "text": text,
                                "type": "unstyled",
                                "depth": 0,
                                "inlineStyleRanges": [{"offset": 0, "length": len(text), "style": "BOLD"}],
                                "entityRanges": [],
                                "data": {},
                            }
                        ],
                        "entityMap": {},
                    }
                ),
            },
            instance=SingleEvent(),
        )

        self.assertFalse(form.is_valid())
        self.assertNotIn("abstract", form.errors)

    def test_model_clean_does_not_raise_for_missing_start_time(self):
        """Missing start_time should remain a Django validation error."""
        event = SingleEvent(
            title="Test event",
            slug="test-event",
            event_title="Test event",
            event_type=EventTypes.TALK,
        )

        with self.assertRaises(ValidationError) as context:
            event.full_clean()

        self.assertIn("start_time", context.exception.error_dict)
