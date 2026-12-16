from io import BytesIO

from PIL import Image
from playwright.sync_api import expect

from home.tests.browser.base import WebsiteBrowserTestCase


class ImageLibraryBrowserTests(WebsiteBrowserTestCase):
    def setUp(self):
        super().setUp()
        self.create_homepage()
        admin = self.create_admin_user()
        self.start_browser()
        self.login(admin.username)

    def test_image_library_rejects_gif_uploads(self):
        self.page.goto(f"{self.live_server_url}/admin/images/add/")
        self.page.locator('input[name="title"]').fill("Animated test")
        self.page.locator('input[type="file"]').set_input_files(
            {
                "name": "animated-test.gif",
                "mimeType": "image/gif",
                "buffer": b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x00\x00\x00\x00\x00,\x00\x00"
                b"\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;",
            }
        )
        self.page.locator('form:has(input[type="file"]) button[type="submit"]').click()

        expect(
            self.page.get_by_text(
                "GIF-Dateien sind in der Bildbibliothek nicht erlaubt."
            )
        ).to_be_visible()

    def test_image_library_accepts_generated_png_uploads(self):
        image_buffer = BytesIO()
        Image.new("RGB", (2, 2), color=(30, 90, 160)).save(image_buffer, format="PNG")

        self.page.goto(f"{self.live_server_url}/admin/images/add/")
        self.page.locator('input[type="file"]').set_input_files(
            {
                "name": "browser-test-image.png",
                "mimeType": "image/png",
                "buffer": image_buffer.getvalue(),
            }
        )
        self.page.locator('input[name="title"]').fill("Browser test image")
        self.page.locator('form:has(input[type="file"]) button[type="submit"]').click()

        expect(
            self.page.get_by_text("Bild ‚Browser test image‘ hinzugefügt.")
        ).to_be_visible()
        expect(self.page.get_by_role("link", name="Browser test image")).to_be_visible()
