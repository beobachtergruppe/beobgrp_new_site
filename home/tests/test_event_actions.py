from datetime import date, datetime, time
from secrets import token_hex
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils.dateparse import parse_datetime
from wagtail.models import (
    GroupApprovalTask,
    GroupPagePermission,
    Page,
    Revision,
    Site,
    Workflow,
    WorkflowPage,
    WorkflowTask,
)

from home.event_actions import (
    EventActionError,
    archive_event_or_request,
    copy_event,
    create_event,
    delete_event_or_request,
    move_event,
)
from home.models import ARCHIVE_PAGE_SLUG, EventPage, EventTypes, SingleEvent
from home.models.home_page import HomePage

BERLIN = ZoneInfo("Europe/Berlin")


class EventActionTests(TestCase):
    def setUp(self):
        self.homepage = Page.get_first_root_node().add_child(
            instance=HomePage(title="Home", slug=f"home-{token_hex(4)}", body=[])
        )
        Site.objects.filter(is_default_site=True).update(is_default_site=False)
        Site.objects.create(hostname="actions.test", root_page=self.homepage, is_default_site=True)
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

    def make_event(self, start, duration=120, live=False):
        event = self.event_page.add_child(
            instance=SingleEvent(
                title="Beobachtungsabend",
                slug=f"event-{token_hex(6)}",
                event_type=EventTypes.OBSERVE,
                start_time=start,
                duration_minutes=duration,
                live=False,
            )
        )
        if live:
            event.save_revision().publish()
        return event

    def latest_revision_start(self, event):
        revision = Revision.objects.filter(object_id=str(event.pk)).latest("created_at")
        return parse_datetime(revision.content["start_time"])

    def test_move_keeps_time_duration_and_parent_and_regenerates_title_and_slug(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), duration=90)
        parent_id = event.get_parent().pk

        moved = move_event(event, date(2030, 5, 12), self.admin)

        self.assertEqual(moved.start_time, datetime(2030, 5, 12, 20, 0, tzinfo=BERLIN))
        self.assertEqual(moved.duration_minutes, 90)
        self.assertEqual(moved.get_parent().pk, parent_id)
        self.assertIn("2030-05-12 20:00", moved.title)
        self.assertIn("2030-05-12", moved.slug)
        self.assertFalse(moved.live)

    def test_move_to_another_month_keeps_the_time_of_day(self):
        event = self.make_event(datetime(2030, 5, 10, 18, 30, tzinfo=BERLIN))

        moved = move_event(event, date(2030, 6, 15), self.admin)

        self.assertEqual(moved.start_time, datetime(2030, 6, 15, 18, 30, tzinfo=BERLIN))

    def test_move_rejects_overlaps_and_allows_touching_events(self):
        self.make_event(datetime(2030, 5, 10, 10, 0, tzinfo=BERLIN))
        overlapping = self.make_event(datetime(2030, 5, 11, 11, 0, tzinfo=BERLIN))
        touching = self.make_event(datetime(2030, 5, 12, 12, 0, tzinfo=BERLIN))

        with self.assertRaises(EventActionError):
            move_event(overlapping, date(2030, 5, 10), self.admin)

        moved = move_event(touching, date(2030, 5, 10), self.admin)
        self.assertEqual(moved.start_time, datetime(2030, 5, 10, 12, 0, tzinfo=BERLIN))

    def test_moving_a_live_event_needs_confirmation_and_republishes_it(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), live=True)
        new_start = datetime(2030, 5, 11, 20, 0, tzinfo=BERLIN)

        with self.assertRaises(EventActionError):
            move_event(event, date(2030, 5, 11), self.admin)

        moved = move_event(event, date(2030, 5, 11), self.admin, confirmed=True)
        self.assertTrue(moved.live)
        self.assertEqual(moved.start_time, new_start)
        self.assertEqual(self.latest_revision_start(moved), new_start)

    def test_copy_creates_a_draft_with_the_same_time_on_another_day(self):
        source = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), duration=90, live=True)

        copied = copy_event(source, datetime(2030, 5, 13, tzinfo=BERLIN).date(), self.admin)

        self.assertFalse(copied.live)
        self.assertEqual(copied.start_time, datetime(2030, 5, 13, 20, 0, tzinfo=BERLIN))
        self.assertEqual(copied.duration_minutes, 90)
        self.assertIn("2030-05-13 20:00", copied.title)
        self.assertEqual(self.latest_revision_start(copied), copied.start_time)
        source.refresh_from_db()
        self.assertEqual(source.start_time, datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))

    def test_copy_onto_an_overlapping_slot_creates_nothing(self):
        source = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        self.make_event(datetime(2030, 5, 13, 19, 0, tzinfo=BERLIN))

        with self.assertRaises(EventActionError):
            copy_event(source, datetime(2030, 5, 13, tzinfo=BERLIN).date(), self.admin)
        self.assertEqual(self.event_page.get_children().count(), 2)

    def test_user_without_page_rights_cannot_move_or_copy(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        user = get_user_model().objects.create_user(username=f"editor-{token_hex(4)}", password="x")

        with self.assertRaises(PermissionDenied):
            move_event(event, date(2030, 5, 11), user)
        with self.assertRaises(PermissionDenied):
            copy_event(event, datetime(2030, 5, 11, tzinfo=BERLIN).date(), user)

    def setup_moderation(self):
        """Editors may add and change. Reviewers may also publish and approve, and approve drafts and live events."""
        User = get_user_model()
        editor = User.objects.create_user(username=f"editor-{token_hex(4)}", password="x")
        reviewer = User.objects.create_user(username=f"reviewer-{token_hex(4)}", password="x")
        editors = Group.objects.create(name=f"Editors {token_hex(4)}")
        moderators = Group.objects.create(name=f"Moderators {token_hex(4)}")
        editor.groups.add(editors)
        reviewer.groups.add(moderators)
        for permission in ("add", "change"):
            GroupPagePermission.objects.create(group=editors, page=self.homepage, permission_type=permission)
        for permission in ("add", "change", "publish"):
            GroupPagePermission.objects.create(group=moderators, page=self.homepage, permission_type=permission)
        task = GroupApprovalTask.objects.create(name="Moderation")
        task.groups.add(moderators)
        workflow = Workflow.objects.create(name="Moderation")
        WorkflowTask(workflow=workflow, task=task, sort_order=0).save()
        WorkflowPage(workflow=workflow, page=self.homepage).save()
        return editor, reviewer, workflow

    def test_editor_cannot_move_a_draft_awaiting_moderation_but_a_reviewer_can(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        editor, reviewer, workflow = self.setup_moderation()
        event.save_revision(user=editor)
        workflow.start(event, editor)

        with self.assertRaises(EventActionError):
            move_event(event, date(2030, 5, 11), editor)
        self.assertEqual(SingleEvent.objects.get(pk=event.pk).start_time.date(), date(2030, 5, 10))

        moved = move_event(event, date(2030, 5, 11), reviewer)
        self.assertEqual(moved.start_time.date(), date(2030, 5, 11))

    def test_editor_move_of_a_live_event_applies_only_after_approval(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), live=True)
        editor, reviewer, _ = self.setup_moderation()

        move_event(event, date(2030, 5, 11), editor, confirmed=True)

        self.assertEqual(SingleEvent.objects.get(pk=event.pk).start_time.date(), date(2030, 5, 10))
        self.assertEqual(self.latest_revision_start(event).date(), date(2030, 5, 11))
        SingleEvent.objects.get(pk=event.pk).current_workflow_state.current_task_state.approve(user=reviewer)

        approved = SingleEvent.objects.get(pk=event.pk)
        self.assertEqual(approved.start_time.date(), date(2030, 5, 11))
        self.assertTrue(approved.live)

    def test_rejected_move_request_leaves_the_live_event_unchanged(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), live=True)
        editor, reviewer, _ = self.setup_moderation()
        move_event(event, date(2030, 5, 11), editor, confirmed=True)

        SingleEvent.objects.get(pk=event.pk).current_workflow_state.current_task_state.reject(user=reviewer)

        rejected = SingleEvent.objects.get(pk=event.pk)
        self.assertEqual(rejected.start_time.date(), date(2030, 5, 10))
        self.assertTrue(rejected.live)

    def test_editor_archive_request_moves_the_live_event_only_after_approval(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), live=True)
        editor, _, _ = self.setup_moderation()

        archive_event_or_request(event, editor)

        self.assertTrue(SingleEvent.objects.get(pk=event.pk).live)
        self.assertEqual(SingleEvent.objects.get(pk=event.pk).get_parent().pk, self.event_page.pk)
        SingleEvent.objects.get(pk=event.pk).current_workflow_state.current_task_state.approve(user=self.admin)

        archived = SingleEvent.objects.get(pk=event.pk)
        self.assertFalse(archived.live)
        self.assertEqual(archived.get_parent().slug, ARCHIVE_PAGE_SLUG)

    def test_editor_cannot_archive_or_request_without_a_moderation_workflow(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN), live=True)
        editor, _, _ = self.setup_moderation()
        # Deactivate the workflows: Wagtail's default one is attached higher in the tree.
        Workflow.objects.update(active=False)

        with self.assertRaises(EventActionError):
            archive_event_or_request(event, editor)
        self.assertTrue(SingleEvent.objects.get(pk=event.pk).live)
        self.assertEqual(SingleEvent.objects.get(pk=event.pk).get_parent().pk, self.event_page.pk)

    def test_editor_cannot_archive_an_event_that_is_locked_by_moderation(self):
        event = self.make_event(datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))
        editor, _, workflow = self.setup_moderation()
        event.save_revision(user=editor)
        workflow.start(event, editor)

        with self.assertRaises(EventActionError):
            delete_event_or_request(event, editor)

    def test_create_makes_a_draft_at_the_given_local_time(self):
        event = create_event(
            self.event_page,
            event_type=EventTypes.OBSERVE,
            event_title="",
            day=date(2030, 5, 10),
            start_time=time(19, 0),
            duration_minutes=120,
            user=self.admin,
        )

        self.assertFalse(event.live)
        self.assertEqual(event.start_time, datetime(2030, 5, 10, 19, 0, tzinfo=BERLIN))
        self.assertIn("2030-05-10 19:00", event.title)
        self.assertEqual(self.latest_revision_start(event), event.start_time)

    def test_create_rejects_missing_titles_bad_durations_and_overlaps(self):
        base = {
            "day": date(2030, 5, 10),
            "start_time": time(19, 0),
            "user": self.admin,
        }
        with self.assertRaises(ValueError):
            create_event(self.event_page, event_type=EventTypes.TALK, event_title=" ", duration_minutes=120, **base)
        with self.assertRaises(ValueError):
            create_event(self.event_page, event_type=EventTypes.OBSERVE, event_title="", duration_minutes=100, **base)

        self.make_event(datetime(2030, 5, 10, 18, 0, tzinfo=BERLIN))
        with self.assertRaises(EventActionError):
            create_event(self.event_page, event_type=EventTypes.OBSERVE, event_title="", duration_minutes=120, **base)
        touching = create_event(
            self.event_page,
            event_type=EventTypes.OBSERVE,
            event_title="",
            day=date(2030, 5, 10),
            start_time=time(20, 0),
            duration_minutes=60,
            user=self.admin,
        )
        self.assertEqual(touching.start_time, datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN))

    def test_create_rejects_an_event_type_outside_the_choices(self):
        with self.assertRaises(ValueError):
            create_event(
                self.event_page,
                event_type="Unbekannt",
                event_title="Titel",
                day=date(2030, 5, 10),
                start_time=time(19, 0),
                duration_minutes=120,
                user=self.admin,
            )
        self.assertEqual(self.event_page.get_children().count(), 0)

    def test_create_rejects_a_parent_page_without_an_event_list(self):
        page_without_list = self.homepage.add_child(instance=EventPage(title="Ohne Liste", slug="ohne-liste", body=[]))

        with self.assertRaises(ValueError):
            create_event(
                page_without_list,
                event_type=EventTypes.OBSERVE,
                event_title="",
                day=date(2030, 5, 10),
                start_time=time(19, 0),
                duration_minutes=120,
                user=self.admin,
            )
