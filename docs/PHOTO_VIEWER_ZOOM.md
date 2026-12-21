# Photo Viewer: Viewport Fit, Zoom, and Scrolling

## Goal

The `PhotoPage` detail view displays a Wagtail photo within the available
viewport. Visitors can zoom in through a set of steps. If the enlarged photo
exceeds the visible area, the photo viewport can be scrolled horizontally and
vertically.

The implementation uses the existing Wagtail and Bulma components. It does not
require additional packages, database fields, or migrations.

## Files involved

| File | Purpose |
| --- | --- |
| `home/templates/home/photo_page.html` | Zoom controls, an accessible image region, and Wagtail image rendering |
| `beobgrp_site/static/css/beobgrp_site.scss` | Image size constraints, scrollable viewport, and zoom-state styling |
| `beobgrp_site/static/js/beobgrp_site.js` | Zoom levels, control states, image measurements, and navbar behavior |
| `home/tests/browser/test_public_content.py` | Browser regression test for image loading, zoom limits, overflow, and reset |

The changes apply to the photo detail page. The zoom controls are not initialized
on other page types.

## Template and controls

In `photo_page.html`, the zoom controls are rendered only if `page.photo` is
present. Otherwise, the template displays “No photo available”. The image
continues to use Wagtail's `{% image %}` tag with the `original` rendition.

| Markup | Purpose |
| --- | --- |
| `class="photo-page__zoom-controls buttons are-small"` | Groups the controls; `buttons are-small` are Bulma classes. |
| `role="group" aria-label="Foto-Zoom"` | Identifies the buttons as a group and gives it an accessible name. |
| `data-photo-zoom="out"` / `data-photo-zoom="in"` | Identifies the zoom-out and zoom-in controls to JavaScript. |
| `data-photo-zoom="reset"` | Resets the view to the fit state. |
| `data-photo-zoom-level` and `aria-live="polite"` | Displays the current zoom level and announces changes to assistive technology. |
| `disabled` | The controls start disabled until a valid image can be measured. JavaScript updates their states afterward. |
| `class="photo-page__viewport"` | Bounds the image area and acts as its scroll container. |
| `tabindex="0"` | Makes the scroll area keyboard-focusable. |
| `role="region" aria-label="Foto; bei Vergrößerung scrollbar"` | Describes the region to assistive technology. |
| `class="photo-page__image"` | Lets CSS and JavaScript target this image. |

## Display and scrolling

The rules in `beobgrp_site.scss` extend the site's general media styles:

| Rule | Effect |
| --- | --- |
| `.photo-page__viewport { width: 100%; }` | Makes the viewport use the available width of its parent. |
| `max-height: 75vh` | Limits its height to 75% of the browser viewport so the photo remains manageable on different screen sizes. |
| `overflow: auto` | Shows scrollbars only when needed, keeping the enlarged image accessible when it exceeds the viewport. |
| `overscroll-behavior: contain` | Prevents scrolling at the edge of the photo container from unnecessarily chaining to an outer scroll area. |
| `max-width: 100%; max-height: 75vh; object-fit: contain` | Keeps the fit-state image within the available width and height without cropping it. |
| `.photo-page__image.is-zoomed` with `max-width: none; max-height: none` | Removes the fit constraints while zoomed so the scroll container can expose the overflow. |

Bulma continues to provide the button styling. The zoom behavior itself comes
from the project-specific `photo-page__...` rules and JavaScript.

## Zoom behavior

The script runs after `DOMContentLoaded`. In that handler, it registers both
the existing navbar burger behavior and the photo controls. If a page has no
matching photo elements, only photo initialization is skipped.

The available zoom levels are:

```text
100%, 125%, 150%, 200%, 250%, 300%, 400%
```

| Logic | Effect |
| --- | --- |
| `measureFitAndRender()` | Waits for the image to load, temporarily removes zoom styles, and measures its fit width. |
| `renderZoom()` | Updates the percentage, zoom class, image width, and disabled states of the controls. |
| Zoom in | Advances to the next level, up to 400%. |
| Zoom out | Moves to the previous level, down to 100%. |
| Reset | Returns to 100%. |
| Return to fit state | Removes the zoom width and resets the viewport's scroll position to the start. |
| Image load and window resize | Trigger a new measurement so zoom is based on the current fit size. |

100% is intentionally the minimum level. At 100%, zoom out is disabled; reset is
also disabled because the view is already reset. This is expected behavior.

## Automated browser test

The test
`PublicGalleryBrowserTests.test_photo_zoom_controls_scale_and_scroll_image`
in `home/tests/browser/test_public_content.py` creates a small Wagtail test setup
with a generated PNG. It checks that:

- the image loads and the controls become available;
- zoom in and out change the displayed level between 100% and 125%;
- the image cannot be zoomed out below 100%;
- at 200%, the enlarged image overflows the viewport both horizontally and
  vertically and can be scrolled inside the container;
- 400% is the maximum level and zoom in is disabled there;
- reset returns to 100% and restores the scroll position to the start.

The existing test
`PublicGalleryBrowserTests.test_gallery_index_photo_and_video_pages_render_and_navigate`
also verifies that a `PhotoPage` without a photo does not show zoom controls.

This test uses the same Playwright and PostgreSQL test environment as the other
website browser tests. See `home/tests/README.md` for test database setup and
execution details.

## Manual verification and result

The photo viewer was checked in a browser against both the Docker development
server (port 8001) and the local Django server (port 8002):

1. Open a photo detail page that has a Wagtail photo.
2. Confirm that the image appears in the fit view and the level reads `100%`.
3. Click “+” and confirm that the level changes to `125%`.
4. Click “−” and confirm that the level returns to `100%`.
5. At a higher zoom level, confirm that image areas outside the viewport remain
   reachable by scrolling.
6. Click “Reset” and confirm that the fit view and initial scroll position are
   restored.

In the local browser test, the image loaded at its natural dimensions of
1080 × 740 pixels. The change from 100% to 125% and back to 100% worked. A
separate check at 200% confirmed that the image exceeded the visible viewport
and was scrollable.

This was a manual browser check; it does not replace automated tests in CI.

## Media and local testing

Wagtail stores image records in the database, while the actual image files are
stored under `MEDIA_ROOT`. The local development database already contained
the image records, but the corresponding files were missing from the local
`media/` directory. The files were copied from the Docker media volume into
that local directory once. Afterward, the local Django server could serve them
independently of the Docker web server:

```bash
./venv/bin/python manage.py runserver 127.0.0.1:8002
```

The local test URL was:

```text
http://localhost:8002/fotogalerien/oststernwarte/deutsches-museum/
```

The media files are not included in the branch: Git ignores the local
`media/` directory. Anyone testing the branch in another development
environment will also need the media files referenced by the Wagtail image
records. The zoom change itself does not add image files.

## Issues encountered

### Internal Server Error caused by invalid template syntax

An invalid `if` line (`% if page.photo %}` instead of `{% if page.photo %}`)
prevented Django from parsing the following `{% else %}` correctly. The page
therefore returned an Internal Server Error. Template `if`/`else`/`endif` tags
must be complete and correctly delimited.

### Zoom controls remained disabled

The controls intentionally start with `disabled` and are enabled only after
successful initialization. A `return` outside a function was invalid
JavaScript and prevented the script from running correctly. Initialization and
the early `return` statements now sit inside the `DOMContentLoaded` handler.
The navbar burger behavior remains in that same handler.

### CSS selector did not match the zoom container

A missing period before `photo-page__zoom-controls` made the intended class
selector into a different CSS selector. The correct selector is
`.photo-page__zoom-controls`. This affected styling, not the image file or
database.

### Existing development banner style was accidentally removed

Reviewing the SCSS diff revealed that the existing `.development-banner`
selector had been removed while adding the zoom rules. The rule was restored so
the banner in `base.html` keeps its previous appearance.

### Photo missing when running local `runserver`

The local database contained the Wagtail image references, but the associated
files were absent from the local `media/` directory. This is distinct from a
template or zoom issue: a database reference alone is not enough if the file is
missing under `MEDIA_ROOT`.

### Port already in use

“That port is already in use” means another process is already listening on the
requested port. Port 8002 was used for the local test. This port conflict is
unrelated to the photo viewer.

### Treebeard compatibility warnings

Treebeard E001 warnings appeared during a local startup. They concern
Page-manager compatibility and did not prevent the tested server from
starting. They were not the cause of the missing local photo files.

## Sharing the branch

The template, SCSS, and JavaScript changes listed above are relevant to the
photo viewer. The local `media/` copy and the PDF guide under `.tmp/` are not
required for the code change and should not be accidentally included as website
code.
