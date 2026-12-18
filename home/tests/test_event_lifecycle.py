import importlib
from datetime import datetime
from secrets import token_hex
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase
from wagtail.models import Page, Revision, Site

from home.models import EventPage, EventTypes, SingleEvent
from home.models.events import archive_event, events_on_default_site, move_event_to_trash
from home.models.home_page import HomePage

BERLIN = ZoneInfo("Europe/Berlin")
migration = importlib.import_module("home.migrations.0028_top_level_archive_and_trash")
migration_plain = importlib.import_module("home.migrations.0029_top_level_pages_plain_page")


class EventLifecycleTests(TestCase):
    def setUp(self):
        self.homepage = Page.get_first_root_node().add_child(
            instance=HomePage(title="Home", slug=f"home-{token_hex(4)}", body=[])
        )
        Site.objects.filter(is_default_site=True).update(is_default_site=False)
        Site.objects.create(hostname="lifecycle.test", root_page=self.homepage, is_default_site=True)
        self.event_page = self.homepage.add_child(instance=EventPage(title="Events", slug=f"events-{token_hex(4)}"))
        self.admin = get_user_model().objects.create_superuser(
            username=f"admin-{token_hex(4)}", email="admin@example.test", password="x"
        )

    def make_event(self, live=True):
        event = self.event_page.add_child(
            instance=SingleEvent(
                title="Beobachtungsabend",
                slug=f"event-{token_hex(6)}",
                event_type=EventTypes.OBSERVE,
                start_time=datetime(2030, 5, 10, 20, 0, tzinfo=BERLIN),
            )
        )
        if live:
            event.save_revision().publish()
        return event

    def test_top_level_pages_are_created_once(self):
        migration.create_top_level_pages(apps, None)

        root_children = Page.get_first_root_node().get_children()
        self.assertEqual(root_children.filter(slug="archiv").count(), 1)
        self.assertEqual(root_children.filter(slug="mülleimer").count(), 1)

    def test_archiving_a_live_event_unpublishes_it_and_hides_it_from_the_site(self):
        event = self.make_event(live=True)

        archived = archive_event(event, self.admin)

        self.assertEqual(archived.get_parent().slug, "archiv")
        self.assertFalse(archived.live)
        self.assertNotIn(archived, events_on_default_site())
        self.assertIsNone(archived.get_site())

    def test_moving_a_draft_to_the_trash_hides_it_from_the_site(self):
        event = self.make_event(live=False)

        trashed = move_event_to_trash(event, self.admin)

        self.assertEqual(trashed.get_parent().slug, "mülleimer")
        self.assertNotIn(trashed, events_on_default_site())

    def test_user_without_permissions_cannot_archive(self):
        event = self.make_event(live=True)
        user = get_user_model().objects.create_user(username=f"editor-{token_hex(4)}", password="x")

        with self.assertRaises(PermissionDenied):
            archive_event(event, user)
        event.refresh_from_db()
        self.assertTrue(event.live)
        self.assertEqual(event.get_parent().slug, self.event_page.slug)

    def test_homepage_typed_archive_page_becomes_a_plain_page_so_events_can_be_archived(self):
        root = Page.get_first_root_node()
        root.get_children().filter(slug="archiv").delete()
        homepage_archive = root.add_child(instance=HomePage(title="Archiv", slug="archiv", body=[]))
        homepage_archive.save_revision()
        event = self.make_event(live=True)

        schema_editor = SimpleNamespace(
            connection=connection,
            execute=lambda sql, params: connection.cursor().execute(sql, params),
        )
        migration_plain.convert_top_level_homepages_to_pages(apps, schema_editor)

        archive = root.get_children().get(slug="archiv")
        self.assertEqual(archive.pk, homepage_archive.pk)
        self.assertIs(archive.specific_class, Page)
        self.assertEqual(Revision.objects.filter(object_id=str(archive.pk)).first().content_type.model, "page")

        archived = archive_event(event, self.admin)
        self.assertEqual(archived.get_parent().slug, "archiv")
