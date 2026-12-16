# Automated Testing

The project uses Django's built-in test runner for all test layers. Model and integration tests use Django `TestCase`; browser tests use Playwright with `StaticLiveServerTestCase`. Every test invocation uses PostgreSQL, including model-only selections.

## Prerequisites

- PostgreSQL 16 configured with the project's `WAGTAIL_DB_*` environment variables.
- The `wagtail` PostgreSQL role has `CREATEDB` permission. Run `./grant_test_db_permission.sh` if needed.
- Python dependencies: `python -m pip install -r test-requirements.txt`.
- Node dependencies and Sass for compiling the site's real styles: `npm install --global sass@1.99.0` and `npm install`.
- Chromium: `playwright install chromium`. On Linux, install missing system packages with `playwright install-deps chromium`.

Set `WAGTAIL_DB_PASSWORD` before running tests. `WAGTAIL_DB_HOST` defaults to `localhost` and `WAGTAIL_DB_PORT` to `5432`.

## Run tests

Select the test settings explicitly; `manage.py` otherwise defaults to development settings:

```bash
export DJANGO_SETTINGS_MODULE=beobgrp_site.settings.test
python manage.py test home.tests
```

The full suite includes the Playwright browser tests and requires Chromium. To run model tests without launching a browser:

```bash
python manage.py test home.tests.test_home_page
```

Run only the browser tests:

```bash
python manage.py test home.tests.browser
```

`./run_checks.sh` runs Ruff lint and format checks, the Django suite with its coverage gate, and `ty`.

The suite also enforces 80% line coverage for first-party Python code in `beobgrp_site`, `home`, and `search`. Test modules and generated migrations are excluded; templates and static assets are outside Python coverage.

## Database and file isolation

The test settings generate a name of the form `beobgrp_test_<random suffix>` for each test process. Django creates and drops that exact database as part of the test-runner lifecycle. Concurrent invocations get independent names. Do not pass `--keepdb`, override the generated name, or point the test settings at the normal `beobgrp_site` database.

The test runner also uses a temporary media directory and temporary compressor output directory; both are removed when the command exits. Normal test failures and handled interrupts still run Django teardown. A force-killed process or machine shutdown may leave a database behind; check PostgreSQL for names with the `beobgrp_test_` prefix before manually removing any stale database.

## Coverage

- Existing model, block, configuration, and anchor tests.
- Admin login/logout and access restrictions.
- HomePage StreamField editing, invalid multi-column validation, draft saving, and publishing through the Wagtail UI.
- Blog-list ordering, visibility, excerpts, links, and empty state.
- Multi-column nested content and responsive desktop/mobile behavior in Chromium.
- Event editor validation and publishing, plus public event filters and reservation states.
- Unhappy paths for overlong event abstracts, invalid event dates, broken links, unsupported media formats, and mismatched GIF/video types.
- Gallery index, photo, and video navigation/rendering.
- Image-library PNG uploads and GIF rejection.
