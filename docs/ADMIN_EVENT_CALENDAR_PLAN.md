# Admin Event Calendar Plan

Tracks GitHub issue [#91](https://github.com/beobachtergruppe/beobgrp_new_site/issues/91): provide a calendar in the Wagtail admin to manage events.

## Goal

Give editors a calendar in the Wagtail admin, reachable from the sidebar, to see, create, copy, move, and unpublish `SingleEvent` pages. Events are never deleted; unpublishing is the way to take them out of circulation.

## Requirements (from the issue)

| # | Requirement | Planned approach |
|---|-------------|------------------|
| 1 | Click a date to create a new `SingleEvent` | Click handler opens a create form prefilled with the clicked date (see "Creating events") |
| 2 | Choose the parent page for the new event from a list | Parent picker lists live `EventPage`s, ordered by `latest_revision_created_at` descending |
| 3 | Copy, move, and paste events | Drag to move; copy/paste via a clipboard (see "Copy, move, paste") |
| 4 | Events are not deleted; unpublishing is easy | No delete action; unpublish links to Wagtail's existing unpublish view |
| 5 | Calendar clearly shows which events are published | Visual state per event (published, draft, unpublished changes) |
| 6 | Event type and title are shown | Calendar event label built from `event_type` and `event_title`/`title` |
| 7 | Reachable from the Wagtail admin sidebar | `register_admin_menu_item` hook in `home/wagtail_hooks/` |

## Existing code facts

- `SingleEvent` (`home/models/events.py`) has `start_time` (`DateTimeField`), `event_type`, `event_title`, `cancelled`, `booked_out`, and `needs_reservation`. It inherits from `Page`.
- `SingleEvent.save()` and `clean()` regenerate `title` and `slug` from `start_time` and `event_title`. Changing a date therefore changes the title and slug as well.
- `SingleEvent` is only allowed under `EventPage` (`EventPage.subpage_types` in `home/models/events.py`). That makes `EventPage` the only valid parent type for the picker and for paste targets.
- `home/wagtail_hooks/` contains only an empty `__init__.py`, so there are no existing admin hooks to extend.
- `settings.TIME_ZONE` is `"UTC"` (`beobgrp_site/settings/base.py`), while the site content is German and events are local. Day assignment for click-to-create and drag-to-move must use the local timezone, not UTC.
- Ordering by latest update already appears in `CommonContextMixin` (`home/models/common.py`), which uses `latest_revision_created_at` and falls back to `first_published_at`. The parent picker should use the same rule.
- Installed versions: Wagtail 8.1, Django 6.1.3 (`requirements.txt`).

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
  - `paste/`, `move/`: server-side actions described below.
- **Front end:** FullCalendar v7 (`dayGridMonth`, `timeGridWeek`, `timeGridDay`, `interaction`) with `timeZone` set to `Europe/Berlin`. Assets are vendored or installed via npm, following the existing `package.json` pattern (Bulma and Sass are already managed there). Do not load from a CDN.

### Showing publication state

Each event label gets a visible status:

- Published (live, no unpublished changes): solid colour.
- Live with unpublished changes: solid colour plus a marker.
- Draft (never published): outlined or grey.
- Cancelled or booked-out: a text badge, matching the public list.

The legend sits above the calendar. The state comes from `Page.live` and `Page.has_unpublished_changes`, not from a separate field.

### Creating events

1. Clicking a day opens a small dialog: event type, optional title, parent `EventPage` picker, and time. The time defaults to a value to be decided (see Open questions).
2. On submit, the server creates the event through Wagtail's normal page workflow: `parent.add_child(instance=...)` followed by `save_revision()`. The event is saved as a draft, so nothing becomes public without an explicit publish.
3. The response redirects to Wagtail's edit view for the new page, so editors can fill in the rest of the fields.

Wagtail's create view does not prefill fields from query parameters. Prefilling therefore needs a small wrapper view or a `before_create_page`-style hook. Confirm the exact mechanism during the spike.

### Copy, move, paste

- **Move (drag and drop):** dropping an event on another day changes `start_time` to that day, keeping the time of day. If the target parent is different, it also moves the page. The change is applied as a new revision; live pages are republished only if the user confirms (see Open questions). Do not write to the database directly, because that bypasses revisions and the `save()` logic that regenerates title and slug.
- **Copy and paste:** "Kopieren" stores the page id in the browser (`sessionStorage`). "Einfügen" on a day sends the id to the server, which calls `page.copy(to=parent, update_attrs={"start_time": ...}, keep_live=False, user=request.user)`. Copies are drafts by default.
- The server re-checks everything on paste or move: the source page still exists, the user can copy or move it, the target is a live `EventPage`, and the user can add children there.

## Risks and things to verify in the spike

1. **Slug collisions:** `SingleEvent` slugs derive from the title, which includes the date. Two events with the same type, title, and start time under the same parent can clash. Confirm whether `copy()` raises or renames, and decide how the UI reports it.
2. **Live pages:** a move or copy that changes `start_time` on a live page must go through a revision, not a bare `save()`. Verify the `save_revision()` and `publish()` behaviour in Wagtail 8.1.
3. **Timezone:** `TIME_ZONE` is `UTC`. Convert `start_time` to `Europe/Berlin` for both day assignment and display. Check how `_get_page_title` formats times so titles and calendar labels agree.
4. **Permissions:** the parent picker must only offer pages where the user can add children. Event listings must hide events the user cannot view or edit.
5. **Calendar library version:** FullCalendar v7 requires `temporal-polyfill`. Check that this works with the project's static pipeline (`django-compressor`, `whitenoise`) and its CSP settings.
6. **Admin styling:** keep the calendar's CSS scoped (for example under one root class) so it does not change the Wagtail admin.

## Delivery phases

1. **Spike:** add the menu item and a read-only month view using FullCalendar v7. Confirm asset loading, timezone, and the create-form prefill mechanism. Document results in this file.
2. **Read API:** implement the events endpoint with permission filtering and publication state. Add focused Django tests for filtering, ordering, timezone, and permission cases.
3. **Create:** click-to-create dialog, parent picker, and draft creation with redirect to edit. Test the parent list ordering and that only live `EventPage`s are offered.
4. **Move and copy/paste:** drag-to-move and clipboard copy/paste, with server-side revalidation. Cover the slug-collision and live-page cases.
5. **Status, unpublish, and polish:** publication-state legend, unpublish links, German UI labels, and responsive layout.
6. **Browser tests and docs:** add Playwright coverage for the calendar to phase 3 of [ADMIN_CMS_PLAYWRIGHT_TEST_PLAN.md](./ADMIN_CMS_PLAYWRIGHT_TEST_PLAN.md). Update the admin documentation.

## Testing

- Unit-level Django tests (existing style in `home/tests/`): endpoint filtering, parent ordering, permission checks, timezone conversion, and move/copy revalidation.
- Browser tests (Playwright, per the CMS test plan): open the calendar from the sidebar, create a draft by clicking a day, copy and paste an event, move an event to another day, and verify the publication-state legend.
- Use the same PostgreSQL test harness described in the CMS test plan.

## Open questions

These decisions affect implementation and should be confirmed before phase 3:

1. **Default time** for click-to-create (for example 19:00), or should the dialog require a time?
2. **Moving live events:** should a moved live event stay live at its new date immediately, or be saved as a draft that needs publishing?
3. **Copies:** draft (proposed default) or immediately live?
4. **Cross-parent moves:** should dragging be allowed between different `EventPage`s, or only between dates within one parent?
5. **Recurring events:** out of scope for now. Confirm this, since it is the main reason to consider `django-scheduler`.
6. **Visibility:** should every user with page edit rights see all events, or only events under pages they can edit?

## Completion criteria

- The "Kalender" menu entry opens a month view of all `SingleEvent`s the user can see, in local time.
- Clicking a day creates a draft `SingleEvent` under a chosen live `EventPage`, and the editor lands on the edit view.
- Copy, paste, and drag-to-move work, and the server rejects actions the user is not allowed to perform.
- Each event shows its type, title, and publication state; unpublishing is available and deletion is not.
- Tests cover the endpoint behaviour, permissions, and timezone conversion; browser tests cover the main workflows.
