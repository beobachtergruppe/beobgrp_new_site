import re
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
            instance=EventPage(
                title="Kalender Termine",
                slug="kalender-termine",
                body=[("event_list", {"event_type": []})],
            )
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
        self.cancelled = self.event_page.add_child(
            instance=SingleEvent(
                title="Abgesagt",
                slug="kalender-abgesagt",
                event_type=EventTypes.OBSERVE,
                event_title="Abgesagter Termin",
                start_time=event_start + timedelta(hours=4),
                duration_minutes=60,
                cancelled=True,
            )
        )
        self.cancelled.save_revision().publish()
        self.booked_out = self.event_page.add_child(
            instance=SingleEvent(
                title="Ausgebucht",
                slug="kalender-ausgebucht",
                event_type=EventTypes.OBSERVE,
                event_title="Ausgebuchter Termin",
                start_time=event_start + timedelta(hours=6),
                duration_minutes=60,
                booked_out=True,
            )
        )
        self.booked_out.save_revision().publish()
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

    def test_cancelled_and_booked_out_events_are_crossed_out_with_a_tooltip(self):
        self.page.goto(self.live_url("/admin/kalender/"))

        expect(self.page.locator("[title='Abgesagt']")).to_have_count(1, timeout=15000)
        expect(self.page.locator("[title='Ausgebucht']")).to_have_count(1)
        cancelled_label = self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Abgesagter Termin")
        expect(cancelled_label).to_have_css("color", "rgb(204, 0, 0)")
        expect(cancelled_label).to_have_css("text-decoration-line", "line-through")
        booked_out_label = self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Ausgebuchter Termin")
        expect(booked_out_label).to_have_css("color", "rgb(0, 85, 204)")
        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Ausgebuchter Termin")).to_have_count(
            1
        )
        expect(booked_out_label).to_have_css("text-decoration-line", "line-through")

    def test_clicking_an_empty_day_creates_a_draft_and_opens_its_edit_view(self):
        day = 27 if timezone.localdate().day == 28 else 28
        target = timezone.localdate().replace(day=day).isoformat()
        self.page.goto(self.live_url("/admin/kalender/"))
        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Entwurf")).to_be_visible(
            timeout=15000
        )

        self.page.locator(f"full-calendar [data-date='{target}']").first.click()
        expect(self.page.get_by_role("dialog")).to_be_visible()
        expect(self.page.get_by_label("Übergeordnete Seite")).to_contain_text("Kalender Termine")
        expect(self.page.get_by_label("Startzeit", exact=True)).to_have_value("20:00")
        expect(self.page.get_by_label("Dauer (HH:MM")).to_have_value("02:00")
        self.page.get_by_label("Titel (für den Beobachtungsabend optional)").fill("Testtermin")
        self.page.get_by_role("button", name="Anlegen").click()

        expect(self.page).to_have_url(re.compile(r"/admin/pages/\d+/edit/"), timeout=15000)

    def test_clicking_an_event_highlights_only_that_event_across_month_changes(self):
        self.page.goto(self.live_url("/admin/kalender/"))
        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Veröffentlicht")).to_be_visible(
            timeout=15000
        )
        highlighted = self.page.locator("full-calendar [style*='box-shadow']")

        self.page.get_by_text("Beobachtungsabend: Veröffentlicht").click()
        expect(highlighted).to_have_count(1)
        expect(highlighted.filter(has_text="Veröffentlicht")).to_have_count(1)

        self.page.get_by_text("Beobachtungsabend: Entwurf").click()
        expect(highlighted).to_have_count(1)
        expect(highlighted.filter(has_text="Entwurf")).to_have_count(1)

        self.page.get_by_role("button", name="Nächster Monat").click()
        self.page.get_by_role("button", name="Vorheriger Monat").click()
        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Entwurf")).to_be_visible(
            timeout=15000
        )
        expect(highlighted.filter(has_text="Entwurf")).to_have_count(1)

    def test_selecting_an_event_scrolls_so_the_actions_and_the_event_are_visible(self):
        self.page.set_viewport_size({"width": 1280, "height": 700})
        self.page.goto(self.live_url("/admin/kalender/"))
        label = self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Veröffentlicht")
        expect(label).to_be_visible(timeout=15000)
        # Wagtail scrolls the <main> element, not the window. Scroll it so the action box, which appears above
        # the calendar, ends up out of view when an event is selected.
        self.page.evaluate("document.querySelector('main').scrollTop = 300")

        label.click()

        expect(self.page.locator("#event-calendar-actions")).to_be_in_viewport()
        expect(label).to_be_in_viewport()

    def test_moving_a_draft_by_clicking_another_day_puts_it_on_that_day(self):
        target = timezone.localdate().replace(day=27 if timezone.localdate().day == 28 else 28)
        self.page.goto(self.live_url("/admin/kalender/"))
        expect(self.page.locator("full-calendar").get_by_text("Beobachtungsabend: Entwurf")).to_be_visible(
            timeout=15000
        )

        self.page.get_by_text("Beobachtungsabend: Entwurf").click()
        self.page.get_by_role("button", name="Verschieben", exact=True).click()
        expect(self.page.locator("#event-calendar-move-pending")).to_be_visible()
        self.page.locator(f"full-calendar [data-date='{target.isoformat()}']").first.click()

        expect(
            self.page.locator(f"full-calendar [data-date='{target.isoformat()}']").get_by_text(
                "Beobachtungsabend: Entwurf"
            )
        ).to_be_visible(timeout=15000)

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
