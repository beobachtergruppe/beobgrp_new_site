from datetime import timedelta
from importlib import import_module

from django.apps import apps
from django.utils import timezone
from playwright.sync_api import expect

from home.models import EventPage, EventTypes, SingleEvent
from home.tests.browser.base import WebsiteBrowserTestCase

migration = import_module("home.migrations.0028_top_level_archive_and_trash")


class AdminCalendarBrowserTests(WebsiteBrowserTestCase):
    def setUp(self):
        super().setUp()
        homepage = self.create_homepage()
        # Browser tests flush the database after each test, which removes the migration-created pages.
        migration.create_top_level_pages(apps, None)
        self.event_page = homepage.add_child(
            instance=EventPage(title="Kalender Termine", slug="kalender-termine", body=[])
        )
        # Create data before starting the browser: Playwright's sync API blocks ORM calls afterwards.
        event_start = timezone.localtime(timezone.now()).replace(hour=12, minute=0, second=0, microsecond=0)
        self.draft = self.event_page.add_child(
            instance=SingleEvent(
                title="Entwurf",
                slug="kalender-entwurf",
                event_type=EventTypes.OBSERVE,
                event_title="Entwurf",
                start_time=event_start,
                duration_minutes=60,
                live=False,
            )
        )
        self.published = self.event_page.add_child(
            instance=SingleEvent(
                title="Veröffentlicht",
                slug="kalender-veroeffentlicht",
                event_type=EventTypes.OBSERVE,
                event_title="Veröffentlicht",
                start_time=event_start + timedelta(hours=2),
                duration_minutes=60,
            )
        )
        self.published.save_revision().publish()
        admin = self.create_admin_user()
        self.start_browser()
        self.login(admin.username)

    def test_calendar_is_in_the_sidebar_and_shows_events_and_greys_out_drafts(self):
        self.assertFalse(self.draft.live)

        self.page.goto(self.live_url("/admin/"))
        expect(self.page.get_by_role("link", name="Kalender").first).to_be_visible()

        self.page.goto(self.live_url("/admin/kalender/"))

        expect(self.page.get_by_text("Beobachtungsabend: Entwurf")).to_be_visible(timeout=15000)
        expect(self.page.get_by_text("Beobachtungsabend: Veröffentlicht")).to_be_visible()
        expect(self.page.locator("[style*='grayscale']").filter(has_text="Entwurf")).to_have_count(1)
        expect(self.page.locator("[style*='grayscale']").filter(has_text="Veröffentlicht")).to_have_count(0)

    def test_archiving_a_draft_from_the_calendar_removes_it(self):
        self.page.goto(self.live_url("/admin/kalender/"))
        expect(self.page.get_by_text("Beobachtungsabend: Entwurf")).to_be_visible(timeout=15000)

        self.page.get_by_text("Beobachtungsabend: Entwurf").click()
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("button", name="Archivieren").click()

        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Entwurf")).to_have_count(
            0, timeout=15000
        )
        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Veröffentlicht")).to_be_visible()
