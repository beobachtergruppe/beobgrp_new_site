import json
from datetime import datetime
from secrets import token_hex
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from wagtail.models import Page, Site

from home.models import EventPage, EventTypes, SingleEvent
from home.models.events import archive_event
from home.models.home_page import HomePage

BERLIN = ZoneInfo("Europe/Berlin")


class EventCalendarTests(TestCase):
    def setUp(self):
        self.homepage = Page.get_first_root_node().add_child(
            instance=HomePage(title="Home", slug=f"home-{token_hex(4)}", body=[])
        )
        Site.objects.filter(is_default_site=True).update(is_default_site=False)
        Site.objects.create(hostname="calendar-view.test", root_page=self.homepage, is_default_site=True)
        self.event_page = self.homepage.add_child(instance=EventPage(title="Events", slug=f"events-{token_hex(4)}"))
        self.admin = get_user_model().objects.create_superuser(
            username=f"admin-{token_hex(4)}", email="admin@example.test", password="x"
        )
        self.client.force_login(self.admin)

    def make_event(self, start, parent=None, duration=120):
        return (parent or self.event_page).add_child(
            instance=SingleEvent(
                title="Beobachtungsabend",
                slug=f"event-{token_hex(6)}",
                event_type=EventTypes.OBSERVE,
                start_time=start,
                duration_minutes=duration,
                live=False,
            )
        )

    def fetch_events(self, start, end):
        response = self.client.get(reverse("event_calendar_events"), {"start": start, "end": end})
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)

    def test_feed_includes_events_overlapping_the_range_in_local_time(self):
        late_event = self.make_event(datetime(2030, 5, 10, 23, 30, tzinfo=BERLIN), duration=60)

        events = self.fetch_events("2030-05-11T00:00:00+02:00", "2030-05-12T00:00:00+02:00")

        self.assertEqual([event["id"] for event in events], [late_event.pk])
        self.assertEqual(events[0]["start"], "2030-05-10T23:30:00+02:00")
        self.assertEqual(events[0]["end"], "2030-05-11T00:30:00+02:00")
        self.assertTrue(events[0]["canEdit"])

    def test_feed_excludes_archived_events_and_events_outside_the_default_site(self):
        start = datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN)
        archived = archive_event(self.make_event(start), self.admin)
        outside_page = Page.get_first_root_node().add_child(
            instance=EventPage(title="Other", slug=f"other-{token_hex(4)}")
        )
        self.make_event(start, parent=outside_page)

        events = self.fetch_events("2030-05-10T00:00:00+02:00", "2030-05-11T00:00:00+02:00")

        self.assertNotIn(archived.pk, [event["id"] for event in events])
        self.assertEqual(events, [])

    def test_feed_rejects_missing_or_empty_ranges(self):
        response = self.client.get(reverse("event_calendar_events"), {"start": "2030-05-10T00:00:00+02:00"})
        self.assertEqual(response.status_code, 400)

        response = self.client.get(
            reverse("event_calendar_events"),
            {"start": "2030-05-10T00:00:00+02:00", "end": "2030-05-10T00:00:00+02:00"},
        )
        self.assertEqual(response.status_code, 400)

    def test_calendar_page_loads_the_feed_url_for_admins_only(self):
        response = self.client.get(reverse("event_calendar"))
        self.assertContains(response, f'data-events-url="{reverse("event_calendar_events")}"')

        self.client.logout()
        user = get_user_model().objects.create_user(username=f"plain-{token_hex(4)}", password="x")
        self.client.force_login(user)
        response = self.client.get(reverse("event_calendar"))
        self.assertEqual(response.status_code, 302)

    def post_action(self, event, action, payload):
        return self.client.post(
            reverse("event_calendar_action", args=[event.pk, action]),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_move_action_moves_a_draft_and_reports_overlaps_with_409(self):
        draft = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        self.make_event(datetime(2030, 5, 12, 19, 0, tzinfo=BERLIN))

        response = self.post_action(draft, "move", {"start": "2030-05-11T20:00:00+02:00"})
        self.assertEqual(response.status_code, 200)
        events = self.fetch_events("2030-05-11T00:00:00+02:00", "2030-05-12T00:00:00+02:00")
        self.assertEqual([event["id"] for event in events], [draft.pk])

        response = self.post_action(draft, "move", {"start": "2030-05-12T20:00:00+02:00"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("überschneidet", json.loads(response.content)["error"])

    def test_actions_reject_bad_input_and_only_accept_post(self):
        draft = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))

        self.assertEqual(self.post_action(draft, "copy", {"date": "kein-datum"}).status_code, 400)
        self.assertEqual(self.post_action(draft, "move", {"start": "kaputt"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("event_calendar_action", args=[draft.pk, "move"])).status_code, 405)
        self.assertEqual(
            self.client.post(reverse("event_calendar_action", args=[draft.pk, "publish"])).status_code, 404
        )

    def test_unpublish_action_takes_a_live_event_offline(self):
        live = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        live.save_revision().publish()

        self.assertEqual(self.post_action(live, "unpublish", {}).status_code, 200)

        live.refresh_from_db()
        self.assertFalse(live.live)
