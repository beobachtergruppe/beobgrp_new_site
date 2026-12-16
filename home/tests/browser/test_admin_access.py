from home.tests.browser.base import WebsiteBrowserTestCase


class AdminAccessBrowserTests(WebsiteBrowserTestCase):
    def setUp(self):
        super().setUp()
        self.create_homepage()
        self.admin = self.create_admin_user()
        self.user = self.create_user()
        self.start_browser()

    def test_anonymous_user_is_redirected_to_admin_login(self):
        self.page.goto(f"{self.live_server_url}/admin/")

        self.assertIn("/admin/login/", self.page.url)
        self.assertTrue(self.page.locator('input[name="username"]').is_visible())

    def test_staff_user_can_log_in_and_log_out(self):
        self.login(self.admin.username)

        self.assertNotIn("/admin/login/", self.page.url)
        self.page.get_by_role("button", name=self.admin.username).click()
        self.page.locator('form[action="/admin/logout/"] button').click()
        self.page.goto(f"{self.live_server_url}/admin/")
        self.assertIn("/admin/login/", self.page.url)

    def test_non_staff_user_cannot_access_admin(self):
        self.login(self.user.username)

        self.page.goto(f"{self.live_server_url}/admin/")

        self.assertFalse(
            self.page.locator('a[href^="/admin/pages/"]').count(),
            self.page.locator("body").inner_text(),
        )
