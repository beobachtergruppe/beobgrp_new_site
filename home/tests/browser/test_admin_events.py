from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from home.models import EventPage, EventTypes
from home.tests.browser.base import WebsiteBrowserTestCase


class EventAuthoringBrowserTests(WebsiteBrowserTestCase):
    def setUp(self):
        super().setUp()
        homepage = self.create_homepage()
        self.event_page = homepage.add_child(
            instance=EventPage(
                title="CMS Event Tests",
                slug="cms-event-tests",
                body=[("event_list", {"event_type": []})],
            )
        )
        self.event_page.save_revision().publish()
        admin = self.create_admin_user()
        self.start_browser()
        self.login(admin.username)

    def test_talk_requires_event_title_referent_and_abstract(self):
        add_url = reverse(
            "wagtailadmin_pages:add",
            args=("home", "singleevent", self.event_page.pk),
        )
        self.page.goto(f"{self.live_server_url}{add_url}")
        self.page.locator('select[name="event_type"]').select_option(EventTypes.TALK)
        self.page.get_by_role("button", name="Mehr Aktionen").click()
        self.page.locator('button[name="action-publish"]').click()

        expect(
            self.page.get_by_text(
                "Titel ist erforderlich für diesen Veranstaltungstyp."
            )
        ).to_be_visible()
        expect(
            self.page.get_by_text(
                "Referent ist erforderlich für diesen Veranstaltungstyp."
            )
        ).to_be_visible()
        expect(
            self.page.get_by_text(
                "Zusammenfassung ist erforderlich für diesen Veranstaltungstyp."
            )
        ).to_be_visible()

    def test_observation_event_can_be_published_from_the_admin(self):
        start_time = timezone.now() + timedelta(days=14)
        event_start = start_time.strftime("%Y-%m-%d %H:%M")
        add_url = reverse(
            "wagtailadmin_pages:add",
            args=("home", "singleevent", self.event_page.pk),
        )
        event_page_url = self.event_page.url

        self.page.goto(f"{self.live_server_url}{add_url}")
        self.page.locator('select[name="event_type"]').select_option(EventTypes.OBSERVE)
        self.page.locator('input[name="start_time"]').fill(event_start)
        self.page.get_by_role("button", name="Mehr Aktionen").click()
        self.page.locator('button[name="action-publish"]').click()

        self.page.goto(self.live_url(event_page_url))

        event_card = self.page.locator(".event-list .card")
        expect(event_card).to_have_count(1)
        expect(event_card).to_contain_text("Beobachtungsabend")
        expect(event_card.get_by_role("link", name="Reservierung")).to_be_visible()
