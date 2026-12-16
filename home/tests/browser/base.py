from secrets import token_hex
from urllib.parse import urljoin, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright
from wagtail.models import Collection, Locale, Page, Site

from home.models import HomePage


class WebsiteBrowserTestCase(StaticLiveServerTestCase):
    def start_browser(self):
        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)
        self.browser = self.playwright.chromium.launch()
        self.addCleanup(self.browser.close)
        self.browser_context = self.browser.new_context(
            viewport={"width": 1280, "height": 900}
        )
        self.addCleanup(self.browser_context.close)
        self.page = self.browser_context.new_page()

    def create_homepage(self, title="Test Homepage", body=None):
        locale, _ = Locale.objects.get_or_create(language_code=settings.LANGUAGE_CODE)
        collection_root = Collection.get_first_root_node()
        if collection_root is None:
            Collection.add_root(instance=Collection(name="Root"))
        root_page = Page.get_first_root_node()
        if root_page is None:
            root_page = Page.add_root(
                instance=Page(title="Root", slug="root", locale=locale)
            )
        homepage = root_page.add_child(
            instance=HomePage(
                title=title,
                slug=f"test-home-{token_hex(6)}",
                body=body or [],
            )
        )
        homepage.save_revision().publish()

        live_server = urlparse(self.live_server_url)
        Site.objects.filter(is_default_site=True).update(is_default_site=False)
        Site.objects.create(
            hostname=live_server.hostname or "localhost",
            port=live_server.port or 80,
            root_page=homepage,
            is_default_site=True,
            site_name=title,
        )
        return homepage

    def create_admin_user(self, username=None):
        username = username or f"browser-admin-{token_hex(6)}"
        return get_user_model().objects.create_superuser(
            username=username,
            email=f"{username}@example.test",
            password="test-password-for-playwright",
        )

    def create_user(self, username=None):
        username = username or f"browser-user-{token_hex(6)}"
        return get_user_model().objects.create_user(
            username=username,
            email=f"{username}@example.test",
            password="test-password-for-playwright",
        )

    def login(self, username):
        self.page.goto(f"{self.live_server_url}/admin/login/")
        self.page.locator('input[name="username"]').fill(username)
        self.page.locator('input[name="password"]').fill("test-password-for-playwright")
        self.page.locator('button[type="submit"]').click()
        self.page.wait_for_load_state("domcontentloaded")

    def live_url(self, path):
        return urljoin(self.live_server_url, path)
