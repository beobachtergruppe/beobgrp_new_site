import json
from datetime import date, datetime
from secrets import token_hex
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse
from wagtail.models import (
    GroupApprovalTask,
    GroupPagePermission,
    Page,
    Site,
    Workflow,
    WorkflowPage,
    WorkflowTask,
)

from home.event_actions import archive_event_or_request, move_event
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
        self.event_page = self.homepage.add_child(
            instance=EventPage(
                title="Events",
                slug=f"events-{token_hex(4)}",
                body=[("event_list", {"event_type": []})],
            )
        )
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

    def setup_editor_with_moderation(self):
        editor = get_user_model().objects.create_user(username=f"editor-{token_hex(4)}", password="x")
        editors = Group.objects.create(name=f"Editors {token_hex(4)}")
        editors.permissions.add(Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin"))
        GroupPagePermission.objects.create(group=editors, page=self.homepage, permission_type="add")
        GroupPagePermission.objects.create(group=editors, page=self.homepage, permission_type="change")
        editor.groups.add(editors)
        moderators = Group.objects.create(name=f"Moderators {token_hex(4)}")
        task = GroupApprovalTask.objects.create(name="Moderation")
        task.groups.add(moderators)
        workflow = Workflow.objects.create(name="Moderation")
        WorkflowTask(workflow=workflow, task=task, sort_order=0).save()
        WorkflowPage(workflow=workflow, page=self.homepage).save()
        return editor, workflow

    def test_feed_does_not_offer_moving_an_event_awaiting_moderation_to_editors(self):
        editor, workflow = self.setup_editor_with_moderation()
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        event.save_revision(user=editor)
        workflow.start(event, editor)

        self.client.force_login(editor)
        events = self.fetch_events("2030-05-10T00:00:00+02:00", "2030-05-11T00:00:00+02:00")

        self.assertEqual([item["id"] for item in events], [event.pk])
        self.assertTrue(events[0]["canEdit"])
        self.assertFalse(events[0]["canMove"])
        self.assertTrue(events[0]["awaitingModeration"])

    def test_feed_offers_editors_moderated_move_unpublish_archive_and_delete_on_live_events(self):
        editor, _ = self.setup_editor_with_moderation()
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        event.save_revision().publish()

        self.client.force_login(editor)
        events = self.fetch_events("2030-05-10T00:00:00+02:00", "2030-05-11T00:00:00+02:00")

        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["needsModeration"])
        self.assertFalse(events[0]["awaitingModeration"])
        self.assertTrue(events[0]["canMove"])
        self.assertTrue(events[0]["canUnpublish"])
        self.assertTrue(events[0]["canArchive"])

    def test_feed_shows_a_moved_event_at_its_requested_date_while_moderation_is_pending(self):
        editor, _ = self.setup_editor_with_moderation()
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        event.save_revision().publish()
        move_event(event, date(2030, 5, 12), editor, confirmed=True)

        self.client.force_login(editor)
        old_day = self.fetch_events("2030-05-10T00:00:00+02:00", "2030-05-11T00:00:00+02:00")
        new_day = self.fetch_events("2030-05-12T00:00:00+02:00", "2030-05-13T00:00:00+02:00")

        self.assertEqual(old_day, [])
        self.assertEqual([item["id"] for item in new_day], [event.pk])
        self.assertEqual(new_day[0]["start"], "2030-05-12T20:00:00+02:00")
        self.assertTrue(new_day[0]["live"])
        self.assertTrue(new_day[0]["awaitingModeration"])
        self.assertEqual(
            new_day[0]["pendingRequest"],
            {"kind": "move", "originalStart": "2030-05-10T20:00:00+02:00"},
        )

    def test_feed_marks_a_requested_archive_at_the_event_date(self):
        editor, _ = self.setup_editor_with_moderation()
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        event.save_revision().publish()
        archive_event_or_request(event, editor)

        self.client.force_login(editor)
        events = self.fetch_events("2030-05-10T00:00:00+02:00", "2030-05-11T00:00:00+02:00")

        self.assertEqual([item["id"] for item in events], [event.pk])
        self.assertEqual(events[0]["start"], "2030-05-10T20:00:00+02:00")
        self.assertEqual(events[0]["pendingRequest"]["kind"], "archive")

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

        response = self.post_action(draft, "move", {"date": "2030-05-11"})
        self.assertEqual(response.status_code, 200)
        events = self.fetch_events("2030-05-11T00:00:00+02:00", "2030-05-12T00:00:00+02:00")
        self.assertEqual([event["id"] for event in events], [draft.pk])

        response = self.post_action(draft, "move", {"date": "2030-05-12"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("überschneidet", json.loads(response.content)["error"])

    def test_move_action_can_move_an_event_to_another_month_and_keeps_its_time(self):
        draft = self.make_event(datetime(2030, 5, 10, 18, 30, tzinfo=BERLIN))
        parent_id = draft.get_parent().pk

        response = self.post_action(draft, "move", {"date": "2030-06-15"})

        self.assertEqual(response.status_code, 200)
        draft.refresh_from_db()
        self.assertEqual(draft.start_time, datetime(2030, 6, 15, 18, 30, tzinfo=BERLIN))
        self.assertEqual(draft.duration_minutes, 120)
        self.assertEqual(draft.get_parent().pk, parent_id)

    def test_move_action_rejects_impossible_dates_with_400(self):
        draft = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))

        self.assertEqual(self.post_action(draft, "move", {"date": "2030-02-31"}).status_code, 400)
        self.assertEqual(self.post_action(draft, "move", {"date": "kaputt"}).status_code, 400)

    def test_actions_reject_bad_input_and_only_accept_post(self):
        draft = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))

        self.assertEqual(self.post_action(draft, "copy", {"date": "kein-datum"}).status_code, 400)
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

    def test_parents_lists_only_live_event_pages_with_an_event_list_on_the_default_site(self):
        self.homepage.add_child(instance=EventPage(title="Entwurf-Seite", slug=f"entwurf-{token_hex(4)}", live=False))
        self.homepage.add_child(instance=EventPage(title="Ohne Liste", slug=f"ohne-{token_hex(4)}", body=[]))
        self.homepage.add_child(
            instance=EventPage(
                title="Im Layout",
                slug=f"layout-{token_hex(4)}",
                body=[
                    (
                        "multi_column",
                        {
                            "max_columns": "2",
                            "min_columns": "1",
                            "width": "full",
                            "content": [("event_list", {"event_type": []})],
                        },
                    )
                ],
            )
        )

        response = self.client.get(reverse("event_calendar_parents"))

        titles = [page["title"] for page in json.loads(response.content)]
        self.assertIn("Events", titles)
        self.assertIn("Im Layout", titles)
        self.assertNotIn("Entwurf-Seite", titles)
        self.assertNotIn("Ohne Liste", titles)

    def test_create_action_creates_a_draft_and_returns_its_edit_url(self):
        payload = {
            "parent": self.event_page.pk,
            "event_type": EventTypes.OBSERVE,
            "event_title": "",
            "date": "2030-05-10",
            "time": "19:00",
            "duration_minutes": 120,
        }
        response = self.client.post(
            reverse("event_calendar_create"), data=json.dumps(payload), content_type="application/json"
        )

        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        event = SingleEvent.objects.get(pk=data["id"])
        self.assertFalse(event.live)
        self.assertEqual(data["editUrl"], reverse("wagtailadmin_pages:edit", args=[event.pk]))

    def test_create_action_reports_bad_input(self):
        payload = {
            "parent": self.event_page.pk,
            "event_type": EventTypes.OBSERVE,
            "event_title": "",
            "date": "2030-05-10",
            "time": "19:00",
            "duration_minutes": 120,
        }
        for changes in ({"parent": 999999}, {"time": "25:00"}, {"duration_minutes": "viel"}):
            with self.subTest(changes=changes):
                response = self.client.post(
                    reverse("event_calendar_create"),
                    data=json.dumps({**payload, **changes}),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    def test_event_edit_form_shows_and_accepts_the_duration_as_hours_and_minutes(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), duration=120)

        response = self.client.get(reverse("wagtailadmin_pages:edit", args=[event.pk]))

        self.assertContains(response, 'name="duration_minutes"')
        self.assertContains(response, 'value="02:00"')
