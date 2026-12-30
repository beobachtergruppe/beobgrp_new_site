import importlib
from datetime import datetime, timezone
from types import SimpleNamespace

from django.apps import apps
from django.test import TestCase
from django.utils.dateparse import parse_datetime
from django.utils.timezone import localtime
from wagtail.models import Page, Revision

from home.models import EventPage, EventTypes, SingleEvent

migration = importlib.import_module("home.migrations.0026_singleevent_start_time_berlin")
SCHEMA_EDITOR = SimpleNamespace(connection=SimpleNamespace(alias="default"))


class TimeZoneMigrationTests(TestCase):
    def setUp(self):
        self.event_page = Page.get_first_root_node().add_child(instance=EventPage(title="Events", slug="tz-events"))
        # The editor typed 20:00, which was stored as 20:00 UTC.
        self.event = self.event_page.add_child(
            instance=SingleEvent(
                title="Beobachtungsabend",
                slug="tz-event",
                event_type=EventTypes.OBSERVE,
                start_time=datetime(2025, 4, 15, 20, 0, tzinfo=timezone.utc),
            )
        )
        self.event.save_revision()

    def latest_revision_start(self):
        revision = Revision.objects.filter(object_id=str(self.event.pk)).latest("created_at")
        return parse_datetime(revision.content["start_time"])

    def test_wall_clock_time_is_kept_and_read_as_berlin_time(self):
        migration._forwards(apps, SCHEMA_EDITOR)

        self.event.refresh_from_db()
        self.assertEqual(localtime(self.event.start_time).hour, 20)
        self.assertEqual(self.event.start_time, datetime(2025, 4, 15, 18, 0, tzinfo=timezone.utc))
        self.assertEqual(self.latest_revision_start(), self.event.start_time)

    def test_reverse_migration_restores_utc_wall_clock_time(self):
        migration._forwards(apps, SCHEMA_EDITOR)
        migration._backwards(apps, SCHEMA_EDITOR)

        self.event.refresh_from_db()
        self.assertEqual(self.event.start_time, datetime(2025, 4, 15, 20, 0, tzinfo=timezone.utc))
        self.assertEqual(self.latest_revision_start(), self.event.start_time)

    def test_missing_and_repeated_wall_clock_times_are_reported(self):
        _, spring_gap = migration.utc_wall_clock_to_berlin(datetime(2025, 3, 30, 2, 30, tzinfo=timezone.utc))
        _, autumn_overlap = migration.utc_wall_clock_to_berlin(datetime(2025, 10, 26, 2, 30, tzinfo=timezone.utc))

        self.assertEqual(spring_gap, "does not exist in Europe/Berlin")
        self.assertEqual(autumn_overlap, "occurs twice in Europe/Berlin")
