from playwright.sync_api import expect

from home.tests.browser.base import WebsiteBrowserTestCase


class AdminAuthoringBrowserTests(WebsiteBrowserTestCase):
    def setUp(self):
        super().setUp()
        self.homepage = self.create_homepage()
        self.admin = self.create_admin_user()
        self.start_browser()
        self.login(self.admin.username)

    def choose_stream_block(self, stream, block_name):
        stream.get_by_title("Einen Block einfügen").last.click()
        self.page.locator('[role="listbox"]:visible').get_by_role(
            "option", name=block_name
        ).click()

    def test_homepage_streamfield_can_be_saved_as_draft_then_published(self):
        edit_url = f"{self.live_server_url}/admin/pages/{self.homepage.pk}/edit/"
        self.page.goto(edit_url)
        self.page.locator('input[name="title"]').fill("CMS Authored Home")

        body = self.page.locator("#body-root")
        self.choose_stream_block(body, "Multi-Spalten-Layout")
        self.page.locator('select[name="body-0-value-max_columns"]').select_option("2")
        self.page.locator('select[name="body-0-value-min_columns"]').select_option("4")
        self.page.locator('select[name="body-0-value-width"]').select_option("half")

        content = self.page.locator('[data-contentpath="content"]')
        self.choose_stream_block(content, "Kopfzeile 2")
        self.page.locator('input[name="body-0-value-content-0-value"]').fill(
            "CMS column heading"
        )
        self.choose_stream_block(content, "Blog-Liste")
        self.page.locator(
            'input[name="body-0-value-content-1-value-excerpt_length"]'
        ).fill("48")

        self.page.get_by_role("button", name="Mehr Aktionen").click()
        self.page.locator('button[name="action-publish"]').click()
        expect(
            self.page.get_by_text(
                "Die minimale Anzahl von Spalten kann nicht größer als die maximale Anzahl sein."
            )
        ).to_be_visible()

        self.page.locator('select[name="body-0-value-min_columns"]').select_option("1")
        self.page.get_by_role("button", name="Entwurf speichern").click()
        self.page.goto(self.live_server_url)
        self.assertEqual(self.page.title(), "Test Homepage")

        self.page.goto(edit_url)
        expect(
            self.page.locator('input[name="body-0-value-content-0-value"]')
        ).to_have_value("CMS column heading")
        self.page.get_by_role("button", name="Mehr Aktionen").click()
        self.page.locator('button[name="action-publish"]').click()

        self.page.goto(self.live_server_url)
        self.assertEqual(self.page.title(), "CMS Authored Home")
        expect(self.page.get_by_text("CMS column heading", exact=True)).to_be_visible()
        expect(self.page.get_by_text("Keine Beiträge vorhanden")).to_be_visible()
