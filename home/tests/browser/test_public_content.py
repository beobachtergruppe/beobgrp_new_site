from datetime import date, timedelta
from io import BytesIO
from secrets import token_hex

from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image as PillowImage
from playwright.sync_api import Locator, expect
from wagtail.images.models import Image as WagtailImage

from home.models import (
    EventPage,
    EventTypes,
    GalleryIndexPage,
    GalleryPage,
    HomePage,
    PhotoPage,
    SingleEvent,
    VideoPage,
)
from home.tests.browser.base import WebsiteBrowserTestCase


class PublicNavigationBrowserTests(WebsiteBrowserTestCase):
    @override_settings(DEBUG=True)
    def test_submenu_toggle_works_on_desktop_and_mobile(self):
        homepage = self.create_homepage()
        menu_page = homepage.add_child(
            instance=HomePage(
                title="Test menu",
                slug=f"test-menu-{token_hex(4)}",
                show_in_menus=True,
            )
        )
        menu_page.save_revision().publish()
        child_page = menu_page.add_child(
            instance=HomePage(
                title="Test submenu page",
                slug=f"test-submenu-{token_hex(4)}",
                show_in_menus=True,
            )
        )
        child_page.save_revision().publish()
        menu_url = menu_page.url

        self.start_browser()
        self.page.goto(self.live_url(menu_url))

        menu_group = self.page.locator(".nav-menu-group").filter(has_text="Test menu")
        submenu = menu_group.locator(".nav-submenu")
        toggle = menu_group.locator(".nav-submenu-toggle")
        expect(submenu).to_be_hidden()
        toggle.click()
        expect(submenu).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "true")
        toggle.click()
        expect(submenu).to_be_hidden()

        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.reload()
        self.page.get_by_role("button", name="menu").click()
        menu_group = self.page.locator(".nav-menu-group").filter(has_text="Test menu")
        submenu = menu_group.locator(".nav-submenu")
        toggle = menu_group.locator(".nav-submenu-toggle")
        expect(submenu).to_be_hidden()
        toggle.click()
        expect(submenu).to_be_visible()
        expect(menu_group.get_by_role("link", name="Test submenu page")).to_be_visible()

    def create_menu_page(self, homepage, title, child_titles):
        menu_page = homepage.add_child(
            instance=HomePage(
                title=title,
                slug=f"menu-{token_hex(4)}",
                show_in_menus=True,
            )
        )
        menu_page.save_revision().publish()
        children = []
        for child_title in child_titles:
            child_page = menu_page.add_child(
                instance=HomePage(
                    title=child_title,
                    slug=f"child-{token_hex(4)}",
                    show_in_menus=True,
                )
            )
            child_page.save_revision().publish()
            children.append(child_page)
        return menu_page, children

    @override_settings(DEBUG=True)
    def test_clicking_a_submenu_item_opens_that_page(self):
        homepage = self.create_homepage()
        menu_page, (child_page,) = self.create_menu_page(homepage, "Test menu", ["Test submenu page"])
        menu_url = menu_page.url
        child_url = child_page.url
        self.start_browser()
        self.page.goto(self.live_url(menu_url))

        menu_group = self.page.locator(".nav-menu-group").filter(has_text="Test menu")
        menu_group.locator(".nav-submenu-toggle").click()
        menu_group.get_by_role("link", name="Test submenu page").click()

        expect(self.page).to_have_url(self.live_url(child_url))

    @override_settings(DEBUG=True)
    def test_opening_one_submenu_closes_the_other(self):
        homepage = self.create_homepage()
        alpha_page, _ = self.create_menu_page(homepage, "Alpha menu", ["Alpha child"])
        self.create_menu_page(homepage, "Beta menu", ["Beta child"])
        alpha_url = alpha_page.url
        self.start_browser()
        self.page.goto(self.live_url(alpha_url))

        alpha_group = self.page.locator(".nav-menu-group").filter(has_text="Alpha menu")
        beta_group = self.page.locator(".nav-menu-group").filter(has_text="Beta menu")
        alpha_toggle = alpha_group.locator(".nav-submenu-toggle")
        beta_toggle = beta_group.locator(".nav-submenu-toggle")
        alpha_toggle.click()
        expect(alpha_group.locator(".nav-submenu")).to_be_visible()
        beta_toggle.click()

        expect(beta_group.locator(".nav-submenu")).to_be_visible()
        expect(alpha_group.locator(".nav-submenu")).to_be_hidden()
        expect(alpha_toggle).to_have_attribute("aria-expanded", "false")
        expect(beta_toggle).to_have_attribute("aria-expanded", "true")

    def remove_page_in_admin(self, page, url_name, confirm_selector):
        self.page.goto(self.live_server_url + reverse(url_name, args=(page.pk,)))
        with self.page.expect_navigation():
            self.page.locator(confirm_selector).click()

    @override_settings(DEBUG=True)
    def test_unpublished_submenu_page_disappears_from_the_menu(self):
        homepage = self.create_homepage()
        menu_page, (_, removed_page) = self.create_menu_page(homepage, "Test menu", ["Kept page", "Removed page"])
        menu_url = menu_page.url
        admin = self.create_admin_user()
        self.start_browser()
        self.login(admin.username)
        menu_group = self.page.locator(".nav-menu-group").filter(has_text="Test menu")

        self.page.goto(self.live_url(menu_url))
        menu_group.locator(".nav-submenu-toggle").click()
        expect(menu_group.get_by_role("link", name="Removed page")).to_be_visible()

        self.remove_page_in_admin(removed_page, "wagtailadmin_pages:unpublish", "main form button[type='submit']")

        self.page.goto(self.live_url(menu_url))
        menu_group.locator(".nav-submenu-toggle").click()
        expect(menu_group.get_by_role("link", name="Removed page")).to_have_count(0)
        expect(menu_group.get_by_role("link", name="Kept page")).to_be_visible()

    @override_settings(DEBUG=True)
    def test_deleted_submenu_page_disappears_from_the_menu(self):
        homepage = self.create_homepage()
        menu_page, (_, removed_page) = self.create_menu_page(homepage, "Test menu", ["Kept page", "Removed page"])
        menu_url = menu_page.url
        admin = self.create_admin_user()
        self.start_browser()
        self.login(admin.username)
        menu_group = self.page.locator(".nav-menu-group").filter(has_text="Test menu")

        self.page.goto(self.live_url(menu_url))
        menu_group.locator(".nav-submenu-toggle").click()
        expect(menu_group.get_by_role("link", name="Removed page")).to_be_visible()

        self.remove_page_in_admin(removed_page, "wagtailadmin_pages:delete", "main form input[type='submit'].serious")

        self.page.goto(self.live_url(menu_url))
        menu_group.locator(".nav-submenu-toggle").click()
        expect(menu_group.get_by_role("link", name="Removed page")).to_have_count(0)
        expect(menu_group.get_by_role("link", name="Kept page")).to_be_visible()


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

    def assert_attribute_endswith(self, element: Locator, attribute: str, suffix: str) -> None:
        value = element.get_attribute(attribute)
        if value is None:
            raise AssertionError(f"Expected the {attribute!r} attribute to be set.")
        self.assertTrue(value.endswith(suffix))

    def test_gallery_navigation_and_icons_work_across_page_levels(self):
        homepage = self.create_homepage()
        gallery_index = self.publish_page(
            homepage,
            GalleryIndexPage(
                title="Icon test archive",
                slug=f"icon-test-archive-{token_hex(4)}",
                description="<p>Archive for navigation icon tests.</p>",
            ),
        )
        gallery = self.publish_page(
            gallery_index,
            GalleryPage(
                title="Icon test gallery",
                slug=f"icon-test-gallery-{token_hex(4)}",
                description="<p>Gallery for navigation icon tests.</p>",
            ),
        )
        image_buffer = BytesIO()
        PillowImage.new("RGB", (32, 32), color=(30, 90, 160)).save(
            image_buffer,
            format="PNG",
        )
        wagtail_image = WagtailImage.objects.create(
            title="Icon test photo",
            file=ContentFile(image_buffer.getvalue(), name="icon-test-photo.png"),
        )
        oldest_photo = self.publish_page(
            gallery,
            PhotoPage(
                title="Oldest icon test photo",
                slug=f"oldest-icon-photo-{token_hex(4)}",
                photo=wagtail_image,
                date=date.today() - timedelta(days=2),
            ),
        )
        video = self.publish_page(
            gallery,
            VideoPage(
                title="Icon test video",
                slug=f"icon-test-video-{token_hex(4)}",
                date=date.today() - timedelta(days=1),
            ),
        )
        newest_photo = self.publish_page(
            gallery,
            PhotoPage(
                title="Newest icon test photo",
                slug=f"newest-icon-photo-{token_hex(4)}",
                photo=wagtail_image,
                date=date.today(),
            ),
        )
        homepage_url = homepage.url
        gallery_index_url = gallery_index.url
        gallery_url = gallery.url

        self.start_browser()
        self.page.goto(self.live_url(gallery_index_url))
        index_up = self.page.locator(".gallery-page__parent-link")
        expect(index_up).to_be_visible()
        self.assertTrue(index_up.get_attribute("href"))
        index_icon = index_up.locator("img")
        self.assert_attribute_endswith(index_icon, "src", "/up.svg")
        self.assertGreater(index_icon.evaluate("(element) => element.naturalWidth"), 0)
        index_up.click()
        self.assertEqual(self.page.url, self.live_url(homepage_url))

        self.page.goto(self.live_url(gallery_index_url))
        self.page.get_by_role("link", name=gallery.title).click()
        gallery_up = self.page.locator(".gallery-page__parent-link")
        expect(gallery_up).to_be_visible()
        self.assert_attribute_endswith(gallery_up, "href", f"{gallery_index.slug}/")
        gallery_icon = gallery_up.locator("img")
        self.assert_attribute_endswith(gallery_icon, "src", "/up.svg")
        self.assertGreater(gallery_icon.evaluate("(element) => element.naturalWidth"), 0)
        gallery_up.click()
        self.assertEqual(self.page.url, self.live_url(gallery_index_url))
        self.page.goto(self.live_url(gallery_url))

        play_icon = self.page.locator('img[alt="Video"]')
        expect(play_icon).to_be_visible()
        self.assert_attribute_endswith(play_icon, "src", "/play.svg")
        self.assertGreater(play_icon.evaluate("(element) => element.naturalWidth"), 0)

        self.page.get_by_role("link", name=newest_photo.title).click()
        photo_up = self.page.get_by_role("link", name="Zurück zur Galerieübersicht")
        expect(photo_up).to_be_visible()
        self.assert_attribute_endswith(photo_up, "href", f"{gallery.slug}/")
        self.assertGreater(photo_up.locator("img").evaluate("(element) => element.naturalWidth"), 0)
        for icon_name, icon_file, destination in (
            ("Vorheriges Foto", "left.svg", oldest_photo),
            ("Nächstes Foto", "right.svg", video),
        ):
            link = self.page.get_by_role("link", name=icon_name)
            expect(link).to_be_visible()
            expect(link).to_have_attribute("title", icon_name)
            icon = link.locator("img")
            self.assert_attribute_endswith(icon, "src", f"/{icon_file}")
            self.assertGreater(icon.evaluate("(element) => element.naturalWidth"), 0)
            self.assert_attribute_endswith(link, "href", f"{destination.slug}/")

        self.page.get_by_role("link", name="Nächstes Foto").click()
        self.assertIn(video.slug, self.page.url)
        video_previous = self.page.locator(".row a:has(img[src$='left.svg'])")
        video_next = self.page.locator(".row a:has(img[src$='right.svg'])")
        for icon_link, destination in (
            (video_previous, newest_photo),
            (video_next, oldest_photo),
        ):
            expect(icon_link).to_be_visible()
            self.assert_attribute_endswith(icon_link, "href", f"{destination.slug}/")
            icon = icon_link.locator("img")
            self.assertGreater(icon.evaluate("(element) => element.naturalWidth"), 0)
        video_previous.click()
        self.assertIn(newest_photo.slug, self.page.url)
        self.page.get_by_role("link", name="Nächstes Foto").click()
        self.assertIn(video.slug, self.page.url)
        video_next.click()
        self.assertIn(oldest_photo.slug, self.page.url)
        photo_up.click()
        self.assertIn(gallery.slug, self.page.url)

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
        expect(self.page.locator(".photo-page__zoom-controls")).to_have_count(0)
        expect(self.page.get_by_text("Test photographer")).to_be_visible()
        expect(self.page.get_by_text("Test observatory")).to_be_visible()
        self.assertIn(photo_url, self.page.url)

        self.page.goto(self.live_url(gallery_url))
        self.page.get_by_role("link", name="Meteor Shower").click()
        expect(self.page.get_by_text("Kein Medien verfügbar")).to_be_visible()
        expect(self.page.get_by_text("Test videographer")).to_be_visible()
        self.assertIn(video_url, self.page.url)

    def test_photo_zoom_controls_scale_and_scroll_image(self):
        homepage = self.create_homepage()
        image_buffer = BytesIO()
        PillowImage.new("RGB", (1800, 1400), color=(30, 90, 160)).save(
            image_buffer,
            format="PNG",
        )
        wagtail_image = WagtailImage.objects.create(
            title="Zoom test image",
            file=ContentFile(image_buffer.getvalue(), name="zoom-test.png"),
        )

        gallery_index = self.publish_page(
            homepage,
            GalleryIndexPage(
                title="Zoom test archive",
                slug=f"zoom-test-archive-{token_hex(4)}",
                description="<p>Zoom test archive.</p>",
            ),
        )
        gallery = self.publish_page(
            gallery_index,
            GalleryPage(
                title="Zoom test gallery",
                slug=f"zoom-test-gallery-{token_hex(4)}",
                description="<p>Zoom test gallery.</p>",
            ),
        )

        photo = self.publish_page(
            gallery,
            PhotoPage(
                title="Zoom test photo",
                slug=f"zoom-test-photo-{token_hex(4)}",
                photo=wagtail_image,
                date=date.today(),
            ),
        )

        photo_url = photo.url
        self.start_browser()
        response = self.page.goto(self.live_url(photo_url))
        if response is None:
            self.fail("The browser navigation did not receive a response.")
        self.assertEqual(response.status, 200)

        zoom_in = self.page.get_by_role("button", name="Foto vergrößern")

        zoom_out = self.page.get_by_role("button", name="Foto verkleinern")
        reset = self.page.get_by_role("button", name="Zurücksetzen")
        level = self.page.locator("[data-photo-zoom-level]")
        viewport = self.page.locator(".photo-page__viewport")
        image = self.page.locator(".photo-page__image")

        toolbar = self.page.locator(".photo-page__toolbar")
        expect(toolbar.locator(".photo-page__navigation a")).to_have_count(0)
        back_link = toolbar.get_by_role("link", name="Zurück zur Galerieübersicht")
        expect(back_link).to_be_visible()
        expect(back_link).to_have_attribute("title", "Zurück zur Galerieübersicht")
        self.assertEqual(
            back_link.locator("img").evaluate("(element) => getComputedStyle(element).width"),
            "20px",
        )
        self.assertEqual(
            self.page.locator(".photo-page__title").evaluate("(element) => getComputedStyle(element).textAlign"),
            "center",
        )
        self.assertTrue(
            toolbar.locator(".photo-page__zoom-controls").evaluate(
                "(zoom) => Boolean(zoom.compareDocumentPosition("
                "zoom.parentElement.querySelector('.photo-page__parent-link')) & 4)"
            ),
        )
        self.assertLessEqual(
            toolbar.evaluate(
                "(toolbar) => {"
                "const zoom = toolbar.querySelector('.photo-page__zoom-controls')"
                ".getBoundingClientRect();"
                "const parent = toolbar.querySelector('.photo-page__parent-link')"
                ".getBoundingClientRect();"
                "return Math.abs((zoom.top + zoom.bottom) / 2 - "
                "(parent.top + parent.bottom) / 2);"
                "}"
            ),
            1,
        )
        expect(zoom_in).to_be_enabled()
        expect(zoom_out).to_be_disabled()
        expect(level).to_have_text("100 %")
        self.assertGreater(image.evaluate("(element) => element.naturalWidth"), 0)

        zoom_in.click()
        expect(level).to_have_text("125 %")
        expect(zoom_out).to_be_enabled()
        expect(reset).to_be_enabled()

        zoom_out.click()
        expect(level).to_have_text("100 %")
        expect(zoom_out).to_be_disabled()
        expect(reset).to_be_disabled()

        for _ in range(3):
            zoom_in.click()
        expect(level).to_have_text("200 %")
        dimensions = viewport.evaluate(
            "(element) => ({"
            "clientWidth: element.clientWidth,"
            "clientHeight: element.clientHeight,"
            "scrollWidth: element.scrollWidth,"
            "scrollHeight: element.scrollHeight"
            "})"
        )
        self.assertGreater(dimensions["scrollWidth"], dimensions["clientWidth"])
        self.assertGreater(dimensions["scrollHeight"], dimensions["clientHeight"])

        for _ in range(3):
            zoom_in.click()
        expect(level).to_have_text("400 %")
        expect(zoom_in).to_be_disabled()

        viewport.evaluate("(element) => element.scrollTo({left: 100, top: 100})")
        self.assertGreater(viewport.evaluate("(element) => element.scrollTop"), 0)
        reset.click()
        expect(level).to_have_text("100 %")
        self.assertEqual(viewport.evaluate("(element) => element.scrollTop"), 0)

        response = self.page.goto(self.live_url(gallery.url))
        if response is None:
            self.fail("The browser navigation did not receive a response.")
        self.assertEqual(response.status, 200)
        overview_link = self.page.get_by_role("link", name="Zurück zur Fotoübersicht")
        expect(overview_link).to_be_visible()
        expect(overview_link).to_have_attribute("title", "Zurück zur Fotoübersicht")
        self.assert_attribute_endswith(overview_link, "href", f"{gallery_index.slug}/")
        self.assertEqual(
            self.page.locator(".gallery-page__header h1").evaluate("(element) => getComputedStyle(element).textAlign"),
            "left",
        )
        self.assertLessEqual(
            self.page.evaluate(
                "() => {"
                "const arrow = document.querySelector('.gallery-page__parent-link')"
                ".getBoundingClientRect();"
                "const title = document.querySelector('.gallery-page__header h1')"
                ".getBoundingClientRect();"
                "return Math.abs((arrow.top + arrow.bottom) / 2 - "
                "(title.top + title.bottom) / 2);"
                "}"
            ),
            1,
        )

        response = self.page.goto(self.live_url(gallery_index.url))
        if response is None:
            self.fail("The browser navigation did not receive a response.")
        self.assertEqual(response.status, 200)
        higher_level_link = self.page.get_by_role(
            "link",
            name="Zurück zur übergeordneten Seite",
        )
        expect(higher_level_link).to_be_visible()
        expect(higher_level_link).to_have_attribute("title", "Zurück zur übergeordneten Seite")
        self.assertGreater(
            higher_level_link.locator("img").evaluate("(element) => element.naturalWidth"),
            0,
        )
        self.assertLessEqual(
            self.page.evaluate(
                "() => {"
                "const arrow = document.querySelector('.gallery-page__parent-link')"
                ".getBoundingClientRect();"
                "const title = document.querySelector('.gallery-page__header h1')"
                ".getBoundingClientRect();"
                "return Math.abs((arrow.top + arrow.bottom) / 2 - "
                "(title.top + title.bottom) / 2);"
                "}"
            ),
            1,
        )
