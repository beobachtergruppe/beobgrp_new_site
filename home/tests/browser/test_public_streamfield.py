from datetime import date, timedelta
from secrets import token_hex

from playwright.sync_api import expect

from home.models import HomePage
from home.tests.browser.base import WebsiteBrowserTestCase


class PublicStreamFieldBrowserTests(WebsiteBrowserTestCase):
    def publish_child_homepage(self, parent, title, published_on, excerpt):
        page = parent.add_child(
            instance=HomePage(
                title=title,
                slug=f"{title.lower().replace(' ', '-')}-{token_hex(4)}",
                publication_date=published_on,
                body=[
                    ("h2", f"{title} heading"),
                    ("paragraph", f"<p>{excerpt}</p>"),
                ],
            )
        )
        page.save_revision().publish()
        return page

    def test_blog_list_shows_public_children_in_date_order_with_truncated_excerpts(
        self,
    ):
        today = date.today()
        homepage = self.create_homepage(body=[("blog_list", {"excerpt_length": 12})])
        older_page = self.publish_child_homepage(
            homepage,
            "Older story",
            today - timedelta(days=2),
            "An older story has a longer preview.",
        )
        newer_page = self.publish_child_homepage(
            homepage,
            "Newer story",
            today - timedelta(days=1),
            "A newer story also has a longer preview.",
        )
        homepage.add_child(
            instance=HomePage(
                title="Draft story",
                slug=f"draft-story-{token_hex(4)}",
                body=[("paragraph", "<p>This should stay hidden.</p>")],
                live=False,
            )
        )
        newer_url = newer_page.url
        older_url = older_page.url

        self.start_browser()
        self.page.goto(self.live_server_url)

        articles = self.page.locator(".blog-list__item")
        expect(articles).to_have_count(2)
        expect(articles.nth(0).locator(".blog-list__title")).to_have_text(
            "Newer story heading"
        )
        expect(articles.nth(1).locator(".blog-list__title")).to_have_text(
            "Older story heading"
        )
        expect(articles.nth(0).locator(".blog-list__excerpt")).to_have_text(
            "A newer stor..."
        )
        self.assertEqual(
            articles.nth(0)
            .get_by_role("link", name="Weiterlesen")
            .get_attribute("href"),
            newer_url,
        )
        self.assertEqual(
            articles.nth(1)
            .get_by_role("link", name="Weiterlesen")
            .get_attribute("href"),
            older_url,
        )

    def test_blog_list_renders_empty_state_without_public_children(self):
        self.create_homepage(body=[("blog_list", {"excerpt_length": 200})])

        self.start_browser()
        self.page.goto(self.live_server_url)

        expect(self.page.get_by_text("Keine Beiträge vorhanden")).to_be_visible()

    def test_multi_column_renders_nested_content_and_blog_list_in_order(self):
        today = date.today()
        homepage = self.create_homepage(
            body=[
                (
                    "multi_column",
                    {
                        "max_columns": "2",
                        "min_columns": "1",
                        "width": "half",
                        "content": [
                            ("paragraph", "<p>First column content.</p>"),
                            ("paragraph", "<p>Second column content.</p>"),
                            ("blog_list", {"excerpt_length": 40}),
                        ],
                    },
                )
            ]
        )
        self.publish_child_homepage(
            homepage,
            "Nested blog story",
            today,
            "Nested blog excerpt.",
        )

        self.start_browser()
        self.page.goto(self.live_server_url)

        first_content = self.page.get_by_text("First column content.", exact=True)
        second_content = self.page.get_by_text("Second column content.", exact=True)
        expect(first_content).to_be_visible()
        expect(second_content).to_be_visible()
        expect(self.page.locator(".blog-list__item")).to_have_count(1)
        rendered_text = self.page.locator("#main-content").inner_text()
        self.assertLess(
            rendered_text.index("First column content."),
            rendered_text.index("Second column content."),
        )
        self.assertLess(
            rendered_text.index("Second column content."),
            rendered_text.index("Nested blog story heading"),
        )

        desktop_columns = [
            first_content.evaluate(
                "(element) => element.closest('.column').getBoundingClientRect().toJSON()"
            ),
            second_content.evaluate(
                "(element) => element.closest('.column').getBoundingClientRect().toJSON()"
            ),
        ]
        self.assertGreater(desktop_columns[1]["x"], desktop_columns[0]["x"])

        self.page.set_viewport_size({"width": 390, "height": 844})
        mobile_columns = [
            first_content.evaluate(
                "(element) => element.closest('.column').getBoundingClientRect().toJSON()"
            ),
            second_content.evaluate(
                "(element) => element.closest('.column').getBoundingClientRect().toJSON()"
            ),
        ]
        self.assertAlmostEqual(mobile_columns[0]["x"], mobile_columns[1]["x"], delta=1)
        self.assertGreater(mobile_columns[1]["y"], mobile_columns[0]["y"])
