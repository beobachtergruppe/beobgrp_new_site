from datetime import date, timedelta
from secrets import token_hex

from django.utils import timezone
from playwright.sync_api import expect

from home.models import (
    EventPage,
    EventTypes,
    GalleryIndexPage,
    GalleryPage,
    PhotoPage,
    SingleEvent,
    VideoPage,
)
from home.tests.browser.base import WebsiteBrowserTestCase


class PublicEventBrowserTests(WebsiteBrowserTestCase):
    def add_event(
        self,
        parent,
        title,
        start_time,
        *,
        event_type=EventTypes.TALK,
        cancelled=False,
        booked_out=False,
        needs_reservation=True,
    ):
        event = parent.add_child(
            instance=SingleEvent(
                start_time=start_time,
                event_type=event_type,
                event_title=title,
                referent="Test speaker",
                abstract="<p>Test event abstract.</p>",
                cancelled=cancelled,
                booked_out=booked_out,
                needs_reservation=needs_reservation,
            )
        )
        event.save_revision().publish()
        return event

    def test_event_list_filters_and_renders_reservation_status(self):
        homepage = self.create_homepage()
        event_page = homepage.add_child(
            instance=EventPage(
                title="Upcoming Events",
                slug=f"upcoming-events-{token_hex(4)}",
                body=[("event_list", {"event_type": [EventTypes.TALK]})],
            )
        )
        event_page.save_revision().publish()
        future = timezone.now() + timedelta(days=60)
        self.add_event(
            event_page,
            "Cancelled lecture",
            future,
            cancelled=True,
        )
        self.add_event(
            event_page,
            "Fully booked lecture",
            future + timedelta(days=1),
            booked_out=True,
        )
        self.add_event(
            event_page,
            "Open lecture",
            future + timedelta(days=2),
            needs_reservation=False,
        )
        self.add_event(
            event_page,
            "Filtered excursion",
            future + timedelta(days=3),
            event_type=EventTypes.EXCURSION,
        )
        self.add_event(
            event_page,
            "Past lecture",
            timezone.now() - timedelta(days=1),
        )
        event_url = event_page.url

        self.start_browser()
        self.page.goto(self.live_url(event_url))

        cards = self.page.locator(".event-list .card")
        expect(cards).to_have_count(3)
        cancelled_card = cards.filter(has_text="Cancelled lecture")
        booked_card = cards.filter(has_text="Fully booked lecture")
        open_card = cards.filter(has_text="Open lecture")
        expect(cancelled_card.locator(".card-header")).to_contain_text("ABGESAGT!")
        expect(booked_card.locator(".event-action-row")).to_contain_text("AUSGEBUCHT!")
        expect(open_card).to_contain_text("Keine Reservierung erforderlich")
        expect(self.page.get_by_text("Filtered excursion")).to_have_count(0)
        expect(self.page.get_by_text("Past lecture")).to_have_count(0)


class PublicGalleryBrowserTests(WebsiteBrowserTestCase):
    def publish_page(self, parent, page):
        created_page = parent.add_child(instance=page)
        created_page.save_revision().publish()
        return created_page

    def test_gallery_index_photo_and_video_pages_render_and_navigate(self):
        homepage = self.create_homepage()
        gallery_index = self.publish_page(
            homepage,
            GalleryIndexPage(
                title="Gallery Archive",
                slug=f"gallery-archive-{token_hex(4)}",
                description="<p>Test gallery archive.</p>",
            ),
        )
        gallery = self.publish_page(
            gallery_index,
            GalleryPage(
                title="Winter Sky",
                slug=f"winter-sky-{token_hex(4)}",
                description="<p>Winter observation photos.</p>",
            ),
        )
        photo = self.publish_page(
            gallery,
            PhotoPage(
                title="Orion Nebula",
                slug=f"orion-nebula-{token_hex(4)}",
                description="<p>Orion above the horizon.</p>",
                author="Test photographer",
                date=date.today(),
                location="Test observatory",
            ),
        )
        video = self.publish_page(
            gallery,
            VideoPage(
                title="Meteor Shower",
                slug=f"meteor-shower-{token_hex(4)}",
                description="<p>A meteor shower recording.</p>",
                author="Test videographer",
                date=date.today() - timedelta(days=1),
                location="Test observatory",
            ),
        )
        gallery_index_url = gallery_index.url
        gallery_url = gallery.url
        photo_url = photo.url
        video_url = video.url

        self.start_browser()
        self.page.goto(self.live_url(gallery_index_url))
        expect(self.page.get_by_role("heading", name="Gallery Archive")).to_be_visible()
        self.page.get_by_role("link", name="Winter Sky").click()
        expect(self.page.get_by_role("link", name="Orion Nebula")).to_be_visible()
        expect(self.page.get_by_role("link", name="Meteor Shower")).to_be_visible()

        self.page.get_by_role("link", name="Orion Nebula").click()
        expect(self.page.get_by_text("Kein Foto verfügbar")).to_be_visible()
        expect(self.page.get_by_text("Test photographer")).to_be_visible()
        expect(self.page.get_by_text("Test observatory")).to_be_visible()
        self.assertIn(photo_url, self.page.url)

        self.page.goto(self.live_url(gallery_url))
        self.page.get_by_role("link", name="Meteor Shower").click()
        expect(self.page.get_by_text("Kein Medien verfügbar")).to_be_visible()
        expect(self.page.get_by_text("Test videographer")).to_be_visible()
        self.assertIn(video_url, self.page.url)
