# Admin Event Calendar Plan

Tracks GitHub issue [#91](https://github.com/beobachtergruppe/beobgrp_new_site/issues/91): provide a calendar in the Wagtail admin to manage events.

## Goal

Give editors a calendar in the Wagtail admin, reachable from the sidebar, to see, create, copy, move, unpublish, archive, and delete `SingleEvent` pages. Events are never permanently deleted; archiving and deleting move them out of the calendar. The calendar only shows events from the default Wagtail site. Each event has a duration, and events may not overlap in time.

## Requirements (from the issue and review)

| # | Requirement | Planned approach |
|---|-------------|------------------|
| 1 | Click a date to create a new `SingleEvent` | Click handler opens a create form prefilled with the clicked date (see "Creating events") |
| 2 | Choose the parent page for the new event from a list | Parent picker lists live `EventPage`s, ordered by `latest_revision_created_at` descending |
| 3 | Copy, move, and paste events | "Verschieben" and "Kopieren" select an event, and a click on another day completes the action; overlapping results are rejected (see "Copy, move, paste") |
| 4 | Unpublish, archive, and delete events | Unpublish keeps the event on the calendar as a draft. Archive and delete move it under the top-level `Archiv` or `Mülleimer` page (see "Unpublish, archive, and delete") |
| 5 | Calendar clearly shows which events are published | Visual state per event (published, draft, unpublished changes) |
| 6 | Event type and title are shown | Calendar event label built from `event_type` and `event_title`/`title` |
| 7 | Reachable from the Wagtail admin sidebar | `register_admin_menu_item` hook in `home/wagtail_hooks/` |
| 8 | Each event has a duration, so several non-overlapping events can share a date | `duration_minutes` field on `SingleEvent` (see "Scheduling rules") |
| 9 | Colliding dates and times are prevented | Overlap check on create, move, copy, paste, and edit (see "Scheduling rules") |
| 10 | Moderators can publish all unpublished `SingleEvent` pages in one step | "Publish All" button with a preview and confirmation (see "Publish All") |

## Existing code facts

- `SingleEvent` (`home/models/events.py`) has `start_time` (`DateTimeField`), `event_type`, `event_title`, `cancelled`, `booked_out`, and `needs_reservation`. It inherits from `Page`. It has no end time or duration yet.
- `SingleEvent.save()` and `clean()` regenerate `title` and `slug` from `start_time` and `event_title`. Changing a date therefore changes the title and slug as well. Titles use local time in the `%Y-%m-%d %H:%M` format (`_get_page_title`).
- `SingleEvent` is only allowed under `EventPage` (`EventPage.subpage_types` in `home/models/events.py`). That makes `EventPage` the only valid parent type for the picker and for paste targets.
- `home/wagtail_hooks/` contains only an empty `__init__.py`, so there are no existing admin hooks to extend.
- `settings.TIME_ZONE` is `"UTC"` and `USE_TZ` is `True` (`beobgrp_site/settings/base.py`). See "Time zone" below.
- Ordering by latest update already appears in `CommonContextMixin` (`home/models/common.py`), which uses `latest_revision_created_at` and falls back to `first_published_at`. The parent picker should use the same rule.
- Installed versions: Wagtail 8.1, Django 6.1.3 (`requirements.txt`).
- The top-level `Archiv` and `Mülleimer` pages exist only in the CMS database. Nothing in this repository creates or references them. Existing data migrations such as `home/migrations/0025_singleevent_length_limits.py` show the pattern to follow.
- Wagtail allows several `Site`s, each with a root page. The calendar uses only the default site (`is_default_site=True`). Wagtail's `Site` validation allows only one default site. A page belongs to that site if it is a descendant of the site's root page.

## Time zone

Decision: option A. `TIME_ZONE` becomes `"Europe/Berlin"`, and existing event times are migrated so that their wall-clock values become Berlin time.

What is wrong today:

- **Storage is correct.** With `USE_TZ = True`, Django stores every datetime as a UTC instant in PostgreSQL. DBCode shows `timestamptz` in the client's time zone, so a stored 20:00 UTC appears as 22:00+02.
- **The container's `TZ` has no effect.** Django sets the process `TZ` to `TIME_ZONE` at startup (`django/conf/__init__.py`).
- **The editor's wall-clock time is read as UTC.** Because `TIME_ZONE` is `UTC`, the event form, `_get_page_title`, and the public cards show the UTC wall-clock. An editor who types 20:00 gets the instant 20:00 UTC, which is 22:00 in Berlin, yet the website shows 20:00.

Migration of `SingleEvent.start_time`, shipped with the setting change:

- Each stored value keeps its UTC wall-clock time, which is the time the editor typed. That wall-clock is reinterpreted as Europe/Berlin and stored as the matching instant. Example: 2025-04-15 20:00 UTC (DBCode: 22:00+02) becomes 2025-04-15 20:00+02 (18:00 UTC). The website and calendar keep showing 20:00.
- Only `SingleEvent.start_time` changes. Titles and slugs already contain the typed wall-clock time, so they stay the same. Other datetimes are real instants, such as `first_published_at` and revision timestamps, and must not change.
- Page revisions store `start_time` in `PageRevision.content_json`. The migration converts those values too, by parsing the ISO value rather than replacing strings. Otherwise restoring an older revision would bring back the wrong time.
- A wall-clock time that does not exist in Berlin (spring gap) or occurs twice (autumn overlap) uses the earlier offset (`zoneinfo` `fold=0`). The migration lists these rows in its output so they can be checked.
- The migration is reversible: reversing it converts Berlin wall-clock values back to UTC wall-clock values. It uses explicit `zoneinfo`, so it does not depend on the setting.
- The spike must check the other datetimes that the site displays, such as blog and sidebar dates, because they shift to Berlin wall-clock after the setting change.

Acceptance check: the example row reads 2025-04-15 20:00:00+02 in DBCode, and the public card and the calendar both show 20:00.


## Scheduling rules

- **Duration:** `SingleEvent` gets a required `duration_minutes` integer field. It is stored in 15-minute steps, between 15 and 1440 minutes. The admin forms show and enter it as `HH:MM`; the database keeps minutes. The migration backfills existing events with the proposed default of 120 minutes (see Open questions).
- **Interval:** an event occupies `[start_time, start_time + duration)`. The end is exclusive, so one event may end exactly when the next one starts.
- **Overlap rule:** an event is rejected if its interval overlaps the interval of any other `SingleEvent`. The check ignores the event being changed, so an event can be moved within its own slot. Identical start times always overlap, so duplicate start times are impossible.
- **Scope:** the check covers all `SingleEvent` pages under the default site (see "Default site scope"), across all `EventPage` parents (proposed; see Open questions). Archived and deleted events are outside the site's tree, so they are excluded.
- **Where it runs:** the calendar create, move, copy, and paste endpoints all use the same validation. `SingleEvent.clean()` runs it too, so the Wagtail edit form enforces it. The publishing rule is enforced on every publish path. A rejected action changes nothing, so validation happens before any write.
- **Publishing:** an event cannot be published if its interval overlaps the interval of any other live `SingleEvent`. Cancelled and booked-out events count, because they stay public. The check uses the revision being published, not the stored row. Published events therefore never overlap each other. Overlaps between unpublished events are not blocked until one of them is published.
- **Concurrency:** the check and the write run in one transaction that first takes a PostgreSQL advisory lock (`pg_advisory_xact_lock`) on a fixed key. Two simultaneous saves therefore cannot both pass the check.
- **Title and slug:** any create, copy, move, or edit that changes `start_time` regenerates `title` and `slug`. A copy never keeps the source's title or slug.

## Library evaluation

Only regularly updated packages are considered. Release dates were checked on PyPI, npm, and GitHub.

| Option | Latest release | Assessment |
|--------|----------------|------------|
| **FullCalendar v7** (JS, MIT core and standard plugins) | 7.2.0 (2026-12-17); v7.0.0 on 2026-06-19 | **Recommended for the UI.** Actively maintained, supports month/week/day views, drag-and-drop through the `interaction` plugin, and ships plain CSS (friendlier to CSP). Breaking changes from v6: `temporal-polyfill` peer dependency and changed CDN paths. |
| FullCalendar v6 | 6.1.22 (2026-10-16), legacy line | Fallback only if v7 causes problems. Do not start new work on it. |
| **django-scheduler** (PyPI) | 0.12.0 (2026-02-15); GitHub pushed 2026-10-09 | Maintained, but it has its own `Event`/`Calendar` models. Using it would create a second source of truth next to `SingleEvent` pages. PyPI metadata lists Django up to 5.2. A smoke test imported its models under Django 6.1.3 in a throwaway environment; the package's test suite was not run. **Not recommended** unless recurring events become a requirement. |
| wagtail-calendar (PyPI) | 1.0.3 (2018-05-16) | Unmaintained; planning-only drag and drop. Reject. |
| django-schedule | 0.5b (no recent upload) | Unmaintained. Reject. |
| django-bootstrap-calendar | 0.1.1 (2016-08-16) | Unmaintained. Reject. |
| wagtail-events | 0.4.0 (2019-07-09) | Event pages only, no calendar UI. Reject. |

No Wagtail-specific calendar package is actively maintained. The plan therefore builds the admin view on Wagtail's own APIs and uses FullCalendar only as the front-end widget.

FullCalendar's "Scheduler" and resource-timeline features are premium. Do not use them. Only the standard, MIT-licensed plugins (`daygrid`, `timegrid`, `interaction`, `list`) are needed.

## Proposed approach

### Architecture

- **Menu item:** a `register_admin_menu_item` hook in a new module under `home/wagtail_hooks/` adds a "Kalender" entry to the admin sidebar.
- **Admin view:** a Wagtail-admin-protected view renders the calendar page. Access requires `wagtailadmin.access_admin` plus page permissions.
- **JSON endpoints** (all require login and CSRF protection on writes):
  - `events/?start=…&end=…`: events in the visible range, each with `id`, `title`, `event_type`, `start`, `live`, `has_unpublished_changes`, `cancelled`, `booked_out`, `edit_url`, `unpublish_url`, and `can_edit`/`can_copy`/`can_move` flags computed from `page.permissions_for_user(user)`.
  - `parents/`: live `EventPage`s the user can add children to, ordered by `latest_revision_created_at` descending.
  - `paste/`, `move/`: server-side actions described below. Rejected requests return HTTP 409 with a German message. The message names the conflicting event only if the user can view it.
  - `publish-all/preview/` (GET) and `publish-all/` (POST): the Publish All preview and confirmation, described below.
  - `unpublish/`, `archive/`, and `delete/` (POST): the actions in "Unpublish, archive, and delete". They replace the `unpublish_url` field in `events/`.
- **Front end:** FullCalendar v7 (`dayGridMonth`, `timeGridWeek`, `timeGridDay`, `interaction`) with `timeZone` set to `Europe/Berlin`. Assets are vendored or installed via npm, following the existing `package.json` pattern (Bulma and Sass are already managed there). Do not load from a CDN.

### Default site scope

The calendar, the overlap checks, and Publish All use one scope: `SingleEvent` pages under the root page of the default `Site`. The calendar looks up the default site on each request. Events under other sites, and pages outside every site such as `Archiv` and `Mülleimer`, never appear in the calendar, never block a time slot, and are never published by Publish All.

- Drafts stay in scope. Unpublished events are shown greyed, as agreed for the publication legend. "Live" in this scope only means "under the default site", not "published".
- If no default site exists, the calendar shows a message and offers no actions.
- The endpoints apply this scope in the database query, so pages outside it are never sent to the browser.

### Showing publication state

Each event label gets a visible status:

- Published (live, no unpublished changes): solid colour.
- Live with unpublished changes: solid colour plus a marker.
- Draft (never published, or unpublished later): greyed out.
- Cancelled: red text with a strikethrough. Booked out: blue text with a strikethrough. Hovering shows a tooltip with "Abgesagt" or "Ausgebucht". If an event is both, cancelled takes precedence in the colour and both states appear in the tooltip.

The legend sits above the calendar. The state comes from `Page.live` and `Page.has_unpublished_changes`, not from a separate field.

### Unpublish, archive, and delete

The calendar and the event's edit view offer three actions:

- **Unpublish** ("Veröffentlichung aufheben"): Wagtail's unpublish. The event stays in its `EventPage` and stays on the calendar as a draft. Its time slot still counts for overlap checks.
- **Archive** ("Archivieren"): unpublishes the event if it is live, then moves it under the top-level `Archiv` page.
- **Delete** ("Löschen"): unpublishes the event if it is live, then moves it under the top-level `Mülleimer` page. Nothing is removed from the database. The button's label says "Löschen", so its help text must say that the event is moved to the Mülleimer.

Rules for archive and delete:

- Archived and deleted events leave the calendar, the overlap checks, and Publish All, because they are no longer under the default site's root page.
- Wagtail's permanent delete is not offered for `SingleEvent` pages anywhere in the admin. How to hide it is a spike item.
- Archive and delete need unpublish and move rights on the event. Wagtail's move rules also check the target page.
- Archive and delete ask for confirmation in the dialog.
- Users without publish rights (for example editors with only "Hinzufügen" and "Bearbeiten") cannot archive, delete, or unpublish directly. Their request starts the page's moderation workflow. The change applies only after a moderator approves it, and the live event stays unchanged until then. A rejected request leaves the live event unchanged. Such a user sees the request buttons only if the event has a workflow with at least one task and the event is not already locked by moderation. Otherwise the action is refused with an error.
- The same applies to moving a live event: a non-publisher's move is saved as a revision and applied on approval. Until then the calendar shows the event at its requested date, with a dashed outline and the label "Verschiebung angefragt". Selecting it shows the original and requested times. The live event itself keeps its original date, so the public site is unchanged.
- Pending archive, delete, unpublish, and edit requests stay at the event's current date and are labelled "Archivierung angefragt", "Löschung angefragt", "Veröffentlichung aufheben angefragt", or "Änderung angefragt".
- An event in `Archiv` or `Mülleimer` can be restored with Wagtail's normal move action. It returns as a draft.

### Top-level pages

- A data migration in the `home` app creates the `Archiv` and `Mülleimer` pages under the Wagtail root if they are missing. It looks each page up by slug first (see Open questions), so an existing page is never duplicated.
- Neither page gets a `Site` entry or a menu link, so the website cannot reach them.
- Verify in the spike that the migration also runs on the empty database used by the test suite, and that running it a second time changes nothing.

### Creating events

1. Clicking a day opens a small dialog: event type, optional title, parent `EventPage` picker, start time, and duration. The defaults for start time and duration are to be decided (see Open questions).
2. On submit, the server creates the event through Wagtail's normal page workflow: `parent.add_child(instance=...)` followed by `save_revision()`. The event is saved as a draft, so nothing becomes public without an explicit publish. The overlap check runs first, inside the locked transaction described under Scheduling rules. A conflict rejects the request and creates nothing.
3. The response redirects to Wagtail's edit view for the new page, so editors can fill in the rest of the fields.

Wagtail's create view does not prefill fields from query parameters. Prefilling therefore needs a small wrapper view or a `before_create_page`-style hook. Confirm the exact mechanism during the spike.

### Copy, move, paste

- Clicking an event selects it and highlights it with a bold label and a frame. The highlight stays on that event across month changes until another event is clicked. The calendar scrolls so that the action box above the calendar and the event are both visible when they fit on screen.
- **Move ("Verschieben"):** the editor selects an event, clicks "Verschieben", and then clicks the target day, the same way as copy and paste. The time of day and the duration are kept, and the parent page never changes. Moving to another month works the same way. No dialog is shown. A live event asks for confirmation on the target click, because it is republished on the new day at once. The overlap check excludes the event itself, and a conflicting move is rejected with the conflicting events named. On success, `title` and `slug` are regenerated from the new start time. The change is applied as a new revision. Do not write to the database directly, because that bypasses revisions and the `save()` logic that regenerates title and slug.
- **Copy and paste:** "Kopieren" stores the page id in the browser (`sessionStorage`). "Einfügen" on a day sends the id to the server, which calls `page.copy(to=parent, update_attrs={"start_time": ...}, keep_live=False, user=request.user)`. Copies are drafts by default. The copy keeps the source's duration and gets a title and slug regenerated from its new start time. The overlap check runs before the copy is created, so a conflicting paste creates nothing.
- The server re-checks everything on paste or move: the source page still exists, the user can copy or move it, the source is not locked by a moderation workflow for this user (an event awaiting approval can only be moved by its reviewers, as in Wagtail's edit view), the target is a live `EventPage`, the user can add children there, and the new interval does not overlap another event.

### Publish All

A moderator can publish all unpublished `SingleEvent` pages in one action, instead of publishing each event from its edit view.

- **Who:** the button appears only in the calendar. A user can confirm the run only if they can publish every unpublished event (`page.permissions_for_user(user).can_publish()`). If they cannot publish one of them, the run does nothing and lists that event for checking.
- **Which events:** every `SingleEvent` page that is not live, whether it was never published or was unpublished after an earlier publish. The scope is not limited to the visible month, but it is limited to events under the default site (see "Default site scope"). Other page types, and live events with unpublished changes, are not included; they are published from their edit view.
- **Preview first:** the button opens a dialog that checks the whole set before anything is published. If there are no problems, it lists the events to publish. If there are problems, it lists a link to the edit view of each event that needs checking, and offers no confirm action.
- **All or nothing:** the run publishes only when the preview shows no problems. A problem is any of: an overlap with a live event, an overlap between two of the unpublished events being published (both would become live together), a missing publish permission on one event, or a revision change since the preview. Any problem means nothing is published.
- **Confirm publishes what was previewed:** the confirm request sends each page id with the latest revision id from the preview. If any revision changed since the preview, the run publishes nothing and the preview is refreshed.
- **Order and transaction:** the checks and all publishes run in one transaction under the same advisory lock as other writes, so a failure part way leaves nothing published. Events are published in start-time order.
- **Same publish path:** each event is published the same way as from the edit view, so the publishing rule and any Wagtail workflow apply. Wagtail's page log should record each publish; verify this in the spike.
- **One-time:** this is a single user action. It does not publish events later on its own.

## Risks and things to verify in the spike

1. **Slug and title on copy and move:** title and slug are regenerated from the new `start_time` on every copy and move, never inherited from the source. The overlap rule prevents two events from sharing a start time, and titles use minute precision in local time, so titles and slugs stay unique. Verify in the spike whether Wagtail's `copy()` adjusts slugs itself, and make sure the regenerated values are stored in the revision before `publish()`.
2. **Live pages:** a move or copy that changes `start_time` on a live page must go through a revision, not a bare `save()`. Verify the `save_revision()` and `publish()` behaviour in Wagtail 8.1.
3. **Timezone:** see "Time zone" above. The migration ships with the setting change, so the calendar never sees a mix of UTC and local values.
4. **Permissions:** the parent picker must only offer pages where the user can add children. Event listings must hide events the user cannot view or edit.
5. **Calendar library version:** FullCalendar v7 requires `temporal-polyfill`. Check that this works with the project's static pipeline (`django-compressor`, `whitenoise`) and its CSP settings.
6. **Admin styling:** keep the calendar's CSS scoped (for example under one root class) so it does not change the Wagtail admin.
7. **Concurrent saves:** two editors can create overlapping events at the same moment. The advisory lock in Scheduling rules is what prevents this. Test it, or document the limitation if a test is not practical.
8. **Unpublished edits:** Wagtail stores unpublished changes in revisions, while the `SingleEvent` row holds the last published or created values. The row-based overlap check therefore cannot see unsaved revision values. An overlap between two unpublished changes can go undetected until one of them is published, and the publishing rule then blocks it. Verify in the spike which Wagtail hook or method covers every publish path: the edit view, workflow approval, and scheduled publishing (`go_live_at`), if used.
9. **Public URLs:** changing the date of a live event changes its slug and therefore its public URL. This is accepted. Event pages have no public content of their own, and nothing links to them: the public UI shows events only as cards in event list blocks, which link to the parent `EventPage` anchor. No redirects are planned.
10. **Bulk publish and workflows:** if a Wagtail moderation workflow applies to these pages, Publish All must submit for approval rather than bypass it. Check the workflow settings in the spike.
11. **Top-level pages in production:** if the migration's slugs do not match the existing `Archiv` and `Mülleimer` pages, it creates duplicates. Confirm the slugs before writing the migration.

## Delivery phases

0. **Time zone:** set `TIME_ZONE` to `Europe/Berlin` and add the data migration described in "Time zone", with tests. Deploy this before the calendar work, so the calendar never sees a mix of UTC and local values.
1. **Spike:** add the menu item and a read-only month view using FullCalendar v7. Confirm asset loading, timezone, and the create-form prefill mechanism. Document results in this file.
2. **Data model and read API:** add `duration_minutes` with a migration that backfills existing events, add a data migration for the `Archiv` and `Mülleimer` pages, add the time-zone change and its data migration if option A is chosen, and enforce the overlap rule in `SingleEvent.clean()` and the publishing rule. Implement the events endpoint with permission filtering and publication state. Add focused Django tests for filtering, ordering, timezone, permission, and overlap cases.
3. **Create:** click-to-create dialog, parent picker, and draft creation with redirect to edit. Test the parent list ordering, that only live `EventPage`s are offered, and that overlapping creates are rejected.
4. **Move and copy/paste:** click-to-move and click-to-paste, with server-side revalidation and overlap rejection. Cover title and slug regeneration, the parent staying unchanged, the live-page cases, concurrent saves where practical, and publish blocking for overlapping events.
5. **Status, unpublish, archive and delete, Publish All, and polish:** publication-state legend, the unpublish, archive, and delete actions, the Publish All preview and confirmation, German UI labels, and responsive layout.
6. **Browser tests and docs:** add Playwright coverage for the calendar to phase 3 of [ADMIN_CMS_PLAYWRIGHT_TEST_PLAN.md](./ADMIN_CMS_PLAYWRIGHT_TEST_PLAN.md). Update the admin documentation.

## Testing

Calendar behaviour is tested in two layers, matching the split in [home/tests/README.md](/home/jdj/projecten/websites/beobgrp_new_site/home/tests/README.md). Each rule is tested once, at the lowest layer that can show it. Browser tests cover user-visible flows only, so they don't repeat the edge cases from the rule tests.

### Rule and endpoint tests (Django `TestCase`, no browser)

- **Overlap rule:** touching events are allowed; overlapping events are rejected for create, move, copy, paste, and edit; an event does not conflict with itself; overlaps across different parents are rejected; duration bounds (15 to 1440 minutes, 15-minute steps) are enforced.
- **Publishing rule:** publishing is blocked by overlap with a live event, including a cancelled one. It is allowed when the event only touches a live event, or overlaps only a draft.
- **Time zone migration:** the example row becomes 2025-04-15 20:00+02, revisions are converted the same way, a spring-gap or autumn-overlap time is reported, and reversing the migration restores the UTC wall-clock values.
- **Copy and move:** title and slug are regenerated from the new start time. A rejected action leaves the source and target unchanged.
- **Unpublish, archive, and delete:** unpublish keeps the event on the calendar. Archive and delete unpublish a live event and move it under the correct top-level page. Events outside the default site, such as archived and deleted events, are excluded from overlap checks, the calendar, and Publish All. Add tests that an archived event with an overlapping time does not block a new event, and that events under a non-default site are not shown. The migration creates each top-level page when it is missing and does nothing when it exists.
- **Endpoints (Django test client):** range filtering; day assignment in `Europe/Berlin` for an event at 23:30 local and on a clock-change day; parent list contains only live `EventPage`s, ordered by latest update; `can_edit`, `can_copy`, and `can_move` follow page permissions; conflict responses name the conflicting event only when the user can view it.
- **Publish All:** publishes only non-live `SingleEvent`s, and only when no problem exists. When any event overlaps a live event or another event being published, or the user lacks publish permission on one, it publishes nothing and lists the events to check. A revision change after the preview also publishes nothing. A second run after success finds nothing to publish.
- **Concurrency:** a `TransactionTestCase` with two threads creates overlapping events on PostgreSQL. Exactly one succeeds. This is the one threaded test, and it is only added if it runs reliably.

### Browser scenarios (Playwright, `home/tests/browser/test_admin_calendar.py`)

Use `WebsiteBrowserTestCase` and its login helpers, as `test_admin_events.py` does. Create the authoring data under test through the UI. Use ORM fixtures only for pre-existing events that are the context for a scenario. Each scenario below is one test method, or a small group of methods.

| # | Scenario | Key assertions |
|---|----------|----------------|
| 1 | Access | An editor with page rights sees "Kalender" in the sidebar and can open it. A user without admin access is redirected to login. |
| 2 | Month view | An event shows its type and title on the correct local day. An event at 23:30 local stays on its local day, not the UTC day. |
| 3 | Publication legend | Draft, published, published with unpublished changes, and cancelled each show the matching legend label. |
| 4 | Create from a day | Clicking a day opens the dialog. The parent picker lists only live `EventPage`s, newest update first. Saving opens the edit view, and the event is a draft that is not on the public list. |
| 5 | Create overlapping | The dialog shows an error that names the conflicting event. The calendar does not change. |
| 6 | Two events on one day | A morning and an afternoon event both appear. Events that touch (10:00 to 12:00 and 12:00 to 14:00) are both accepted. |
| 7 | Copy and paste | Copying an event and pasting it on another day creates a draft with a new title. The original is unchanged. |
| 8 | Paste onto overlap | The paste is rejected with a message, and the calendar shows no new event. |
| 9 | Move with "Verschieben" | Selecting an event, clicking "Verschieben", and then clicking another day moves the event there, and the calendar shows it on the new day. |
| 10 | Move onto overlap | The move is rejected, the event stays on its original day, and a message names the conflicting event. |
| 11 | Publish blocked | Publishing an event that overlaps a live event from the edit view shows an error naming the live event. The event stays a draft. |
| 12 | Publish allowed | Publishing an event that only touches a live event succeeds. The event card appears on the public event list with the correct start time. |
| 13 | Unpublish, archive, delete | Unpublish keeps the event on the calendar as a draft. Archive and delete remove it from the calendar. Wagtail's permanent delete is not offered. |
| 14 | Clock change day | An event at 01:30 local on the day the clocks change shows on that day, with the correct time on its public card. |
| 15 | Responsive smoke | On a mobile viewport the calendar and dialog are usable, with no horizontal page overflow. |
| 16 | Publish All with a conflict | The dialog lists a link to the edit view of each event that needs checking, offers no confirm action, and publishes nothing. |
| 17 | Publish All success | After confirming, every unpublished event is published and appears on the public list. |
| 18 | Publish All permission | An editor who cannot publish every unpublished event gets no confirm action, and the dialog lists the events to check. |

Scenarios 4 to 13 stay on separate test methods, so a failure in one does not hide the others.

### Selectors, dates, and data

- The calendar must expose accessible names: each day cell and event includes its date, type, title, and status, and every dialog field has a label. Tests use `get_by_role` and `get_by_label`. Add `data-` attributes only where accessible names are not enough.
- Open the calendar on a known month with a query parameter (for example `?date=YYYY-MM`), so tests do not depend on today's date. Use dates in the future, and pick a month per test.
- Each test creates its own parent `EventPage` and uses unique title tokens, as the CMS plan requires.
- The "Verschieben" flow is covered by one browser scenario (9). The move rules, including cross-month moves, keeping the time of day and the parent, and impossible dates, are covered by endpoint and service tests.
- Capture screenshots, traces, and browser console errors on failure, as the CMS plan requires.

### Delivery

Each browser scenario lands with the phase that adds its feature: 4 to 6 with create (phase 3), 7 to 10 with move and copy/paste (phase 4), 11 to 12 with publishing rules (phase 2 or 4), and 1, 2, 3, 13, 14, and 15 with the read view and polish (phases 1 and 5). Scenarios 16 to 18 land with Publish All (phase 5). Update the coverage list in [home/tests/README.md](/home/jdj/projecten/websites/beobgrp_new_site/home/tests/README.md) in phase 6.


## Open questions

These decisions affect implementation and should be confirmed before phase 3:

1. **Defaults** for click-to-create: implemented as start time 20:00 and duration 120 minutes, both editable in the dialog. The migration backfill uses 120 minutes too.
2. **Moving live events:** should a moved live event stay live at its new date immediately, or be saved as a draft that needs publishing? Currently: republished on the new day after the editor confirms.
3. **Copies:** draft (proposed default) or immediately live?
4. **Recurring events:** out of scope for now. Confirm this, since it is the main reason to consider `django-scheduler`.
5. **Visibility:** should every user with page edit rights see all events, or only events under pages they can edit?
6. **Overlap scope:** proposed: an event conflicts with any other `SingleEvent`, across all parents. Or should each `EventPage` have its own schedule?
7. **Public end time:** should the public event list show the end time as well as the start time?
8. **Top-level page slugs:** what are the exact slugs of the existing `Archiv` and `Mülleimer` pages? The migration must match them, or it will create duplicates.
9. **Who can archive and delete:** proposed: the same users who can unpublish the event. Or should only moderators be allowed?

## Completion criteria

- The "Kalender" menu entry opens a month view of all `SingleEvent`s the user can see, in local time.
- Clicking a day creates a draft `SingleEvent` under a chosen live `EventPage`, and the editor lands on the edit view.
- Copy and paste, and move by clicking another day, work, and the server rejects actions the user is not allowed to perform.
- Every event has a duration. Overlapping create, move, copy, paste, and edit are rejected with a clear message. Touching events (one ends as the next starts) are allowed.
- The calendar shows only events under the default Wagtail site's root page. Unpublished events appear greyed out, and pages under other sites or outside any site never appear.
- Copies and moved events get a title and slug regenerated from their new start time.
- A moderator can preview Publish All. If every unpublished `SingleEvent` can be published, it publishes them all in one step. If any cannot, it publishes nothing and lists links to the events to check.
- Each event shows its type, title, and publication state. Unpublish, archive, and delete are available. Archived and deleted events leave the calendar, and Wagtail's permanent delete is not offered.
- Tests cover the endpoint behaviour, permissions, and timezone conversion; browser tests cover the main workflows.
