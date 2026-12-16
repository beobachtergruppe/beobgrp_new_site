# Admin CMS and Website Browser Test Plan

## Goal

Add browser-based end-to-end tests that exercise the Wagtail admin CMS and verify that content created or edited there is correctly presented on the public website. Keep the existing Django model tests as the fast unit-level layer; browser tests should cover real forms, navigation, validation, publishing, and rendered pages. All test layers—model, integration, and browser—must use PostgreSQL, matching the database used by the running site.

## Proposed approach

- Use Django's test runner and `python manage.py test` for both the existing Django tests and browser tests. Use Django-compatible test classes; do not add pytest or pytest-django for this suite.
- Use the Playwright Python API in `django.contrib.staticfiles.testing.StaticLiveServerTestCase`, which serves the application locally for the browser test and uses Django's test database lifecycle.
- Use dedicated PostgreSQL test settings and an explicit test command. `manage.py` defaults to development settings, so tests must never rely on that default.
- Keep browser tests in a separate test package so model-only selections remain quick and do not launch a browser. All selections still use a disposable PostgreSQL test database.
- Use Playwright's accessible locators (`get_by_role`, `get_by_label`, and `get_by_text`) and assert user-visible outcomes. Avoid selectors tied to Wagtail's generated CSS classes or internal markup.
- Start with Chromium. Add other browser engines only if cross-browser support becomes a stated requirement.

## PostgreSQL isolation and cleanup

Each test command invocation—whether it runs model tests, browser tests, or the full suite—must use its own disposable PostgreSQL test database with a random suffix, for example `beobgrp_test_a1b2c3d4...`. Concurrent invocations must each get a different database. Test cases within one invocation share that database and rely on Django's per-test isolation; creating a separate database per test method is unnecessary overhead.

The test settings and launcher should:

1. Generate a database name from a fixed test-only prefix and a high-entropy random suffix for each invocation. Keep it within PostgreSQL's identifier length limit.
2. Set `DATABASES["default"]["TEST"]["NAME"]` to that exact generated name in the dedicated test settings. Read connection credentials and host from the project's PostgreSQL environment configuration; never use the normal `beobgrp_site` database as the test database.
3. Use Django's test runner to create the database, apply migrations, run the selected tests, and drop the database during teardown. The launcher should call `manage.py test` with the test settings and must not use `--keepdb`.
4. Create only test-owned setup data: a Wagtail site rooted at the test home page, staff/superuser accounts, and any required groups or fixtures. Do not restore or copy development/production content.
5. In browser tests, use `StaticLiveServerTestCase` to run the test server and shut it down as part of the Django test lifecycle. Use a per-run temporary media directory and clean it up after the run.
6. Make setup and teardown failures visible, including the generated database name if Django cannot remove it. Django can clean up after ordinary test failures and handled interrupts; document that an ungraceful process kill or machine shutdown can leave a test database behind.

Add defensive checks that the generated name matches the strict test prefix-and-random-suffix format and can never equal the development database name. Let Django perform database creation and removal rather than adding separate database-management SQL. Do not use a fixed `test_beobgrp_site` name or Django's `--keepdb`. The PostgreSQL role used for tests needs `CREATEDB` permission.

The current `beobgrp_site.settings.test` uses in-memory SQLite, while `beobgrp_site.settings.base` configures PostgreSQL with the normal site database name and `manage.py` defaults to development settings. Change the test settings to use PostgreSQL and a generated test database name; keep default development and production database behavior unchanged. Document one explicit command that selects the test settings and invokes `manage.py test`. Update the existing testing documentation, which currently describes a fixed test database.

## Test coverage

### 1. Harness and admin access

- Verify `manage.py test` creates a fresh random-suffix PostgreSQL database, applies migrations, and removes the database after both passing and intentionally failing test runs.
- Confirm an anonymous visitor can access public pages but is redirected to Wagtail login when opening `/admin/`.
- Log in as a test editor and verify the Wagtail dashboard loads; verify logout ends the authenticated session.
- Verify a non-staff user cannot access admin pages. Add role-specific publish restrictions only after confirming the project's intended Wagtail groups and permissions.

### 2. CMS authoring and publishing

Cover representative workflows through the actual admin UI:

- Create/edit a page, save a draft, preview it, publish it, and verify the live public URL and visible content.
- Edit a published page, verify the draft change is not public before publishing, then publish and verify the updated content.
- Exercise the HomePage's title and body editor, including at least one representative StreamField block.
- Through the HomePage editor, add a BlogListBlock and a Multi-Column Layout with nested content; verify the excerpt-length and column/width controls can be edited and saved. Verify the admin reports a validation error when the minimum column count exceeds the maximum.
- Create an EventPage and a SingleEvent. Verify required-field errors, event-type-specific fields, generated title/slug behavior, and the public event state for reservation, cancelled, and booked-out options.
- Create a gallery hierarchy (GalleryIndexPage, GalleryPage, and a PhotoPage or VideoPage); verify required metadata, draft/publish behavior, and the public gallery/detail pages.
- Verify revision/preview, unpublish, and delete confirmation flows where available in the Wagtail UI.
- Exercise promotion/SEO fields that are used by the public templates, and confirm the resulting rendered metadata or visibility when that behavior is user-facing.

### 3. Media and validation

- Upload or select a small generated image and verify it appears in the intended page and public rendering.
- Verify the image library rejects a `.gif` upload with the expected validation feedback.
- Verify VideoPage accepts supported GIF/video document types only when the selected media type matches the file extension, and rejects mismatches or unsupported types.
- Keep all uploaded files in a per-run temporary media directory; never write test uploads into the repository's normal media library.

### 4. Public website journeys

- Check the homepage, primary navigation/footer, and a representative page created in the CMS.
- Verify BlogListBlock shows only live, public child HomePages, orders entries by their effective publication date, truncates excerpts at the configured length, and links to each page. Verify its empty state when there are no eligible children.
- Verify Multi-Column Layout renders nested blocks in the saved order and applies the configured desktop width and column counts; check the mobile behavior for layouts that stack versus retain multiple columns. Include a blog list nested in a multi-column layout.
- Check event list/detail output, including date/title and the cancelled or booked-out state.
- Check the gallery index, a gallery, and photo/video detail navigation and metadata.
- Exercise `/search/` with a known test-only result and a no-results query.
- Check an unknown page returns the expected not-found page.
- Add a small desktop and mobile viewport smoke test for key pages; focus on visible navigation/content and obvious overflow rather than brittle pixel-perfect screenshots.

## Test data and reliability

- Give every test-created title, slug, email, and search term a unique per-run token so tests do not depend on production data or collide with each other.
- Prefer Django test setup helpers for the site root and users; create content through the UI in tests that cover authoring and use ORM-created fixtures only for read-only rendering cases.
- Use generated, minimal image/video fixtures rather than checked-in personal or production media.
- Wait for visible state and navigation conditions, not fixed sleeps. Capture a screenshot, browser console errors, server output, and Playwright trace on failure; avoid retaining secrets or unnecessary user data in artifacts.
- Keep public assertions focused on user-visible results. Use database assertions only where needed to diagnose persistence or cleanup, not as a substitute for browser behavior.

## Delivery phases

1. **PostgreSQL test harness:** update test settings to use PostgreSQL, generate a unique test database name per invocation, and use Django's test runner for creation/teardown. Run the existing model suite against PostgreSQL and prove simultaneous runs use different databases and cleanup works after a forced test failure.
2. **Browser harness and admin happy path:** add Playwright and `StaticLiveServerTestCase`, then cover login/logout and one draft-preview-publish workflow for a representative page; establish stable accessible locators.
3. **Core content workflows:** add blog-list and multi-column authoring/rendering flows, then event and gallery workflows, field validation, media behavior, and public rendering assertions.
4. **Site journeys and edge cases:** cover search, not-found, unpublish/delete, permissions, and responsive smoke tests according to the actual product requirements.
5. **Automation and documentation:** document PostgreSQL, browser prerequisites, and the command that runs Django tests with the test settings; add CI PostgreSQL service setup, browser installation, and execution with failure artifacts. Keep CI databases isolated using the same lifecycle guarantees as local runs.

## Completion criteria

- A documented `manage.py test` command runs all selected tests against PostgreSQL without using or modifying the normal `beobgrp_site` database.
- Two simultaneous runs can execute without database-name collisions or shared test content.
- Every invocation, including model-only test runs, gets a random-suffix PostgreSQL test database that Django removes after completion; setup and cleanup failures are explicit and actionable.
- Browser tests cover BlogListBlock filtering/order/excerpts/links and multi-column validation, nested content, and responsive rendering.
- Tests cover admin authentication, representative create/edit/publish and validation paths for events and galleries, and the resulting public pages.
- Existing model tests run against PostgreSQL without requiring Playwright browser binaries.
