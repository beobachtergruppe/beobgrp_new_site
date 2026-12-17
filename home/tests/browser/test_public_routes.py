from secrets import token_hex

from django.core.management import call_command
from playwright.sync_api import expect

from home.tests.browser.base import WebsiteBrowserTestCase


class PublicRouteBrowserTests(WebsiteBrowserTestCase):
    def test_search_returns_published_pages_and_no_results_message(self):
        search_token = f"browsersearch{token_hex(6)}"
        title = f"Searchable {search_token}"
        self.create_homepage(title=title)
        call_command("update_index", verbosity=0)
        self.start_browser()

        self.page.goto(f"{self.live_server_url}/search/?query={search_token}")

        expect(self.page.get_by_role("link", name=title)).to_be_visible()
        self.page.goto(f"{self.live_server_url}/search/?query=missing-{token_hex(6)}")
        expect(self.page.get_by_text("No results found")).to_be_visible()

        for page_number in ("not-a-number", "999"):
            self.page.goto(f"{self.live_server_url}/search/?query={search_token}&page={page_number}")
            expect(self.page.get_by_role("link", name=title)).to_be_visible()

    def test_unknown_page_returns_the_website_not_found_page(self):
        self.create_homepage()
        self.start_browser()

        response = self.page.goto(f"{self.live_server_url}/not-a-page-{token_hex(6)}/")

        if response is None:
            self.fail("The browser navigation did not receive a response.")
        self.assertEqual(response.status, 404)
        expect(self.page.get_by_role("heading", name="Page not found")).to_be_visible()
