// Source for home/static/js/event_calendar.js. Rebuild with `npm run build:calendar`.
import "temporal-polyfill/global";
import "@fullcalendar/web-component/skeleton.styles";
import "@fullcalendar/web-component/themes/classic/theme.styles";
import classicPaletteCss from "@fullcalendar/web-component/themes/classic/palette.css";
import "@fullcalendar/web-component/global";
import classicTheme from "@fullcalendar/web-component/themes/classic";
import dayGridPlugin from "@fullcalendar/web-component/daygrid";
import deLocale from "@fullcalendar/web-component/locales/de";

const palette = new CSSStyleSheet();
palette.replaceSync(classicPaletteCss);
document.adoptedStyleSheets = [...document.adoptedStyleSheets, palette];

const calendarElement = document.querySelector("full-calendar[data-events-url]");

if (calendarElement) {
  const eventsUrl = calendarElement.dataset.eventsUrl;

  calendarElement.options = {
    plugins: [classicTheme, dayGridPlugin],
    locales: [deLocale],
    locale: "de",
    timeZone: "Europe/Berlin",
    firstDay: 1,
    initialView: "dayGridMonth",
    headerToolbar: { left: "prev,next today", center: "title", right: "" },
    events: (info) => {
      const params = new URLSearchParams({ start: info.startStr, end: info.endStr });
      return fetch(`${eventsUrl}?${params}`, { credentials: "same-origin" }).then((response) => {
        if (!response.ok) {
          throw new Error(`Termine konnten nicht geladen werden (${response.status}).`);
        }
        return response.json();
      });
    },
    eventContent: (arg) => {
      const { eventType, eventTitle, cancelled, bookedOut, hasUnpublishedChanges } = arg.event.extendedProps;
      const badges = [];
      if (cancelled) badges.push("abgesagt");
      if (bookedOut) badges.push("ausgebucht");
      if (hasUnpublishedChanges) badges.push("ungeprüfte Änderungen");
      const suffix = badges.length ? ` (${badges.join(", ")})` : "";
      const label = eventTitle ? `${eventType}: ${eventTitle}` : eventType;
      return { html: `<span>${escapeHtml(label)}${escapeHtml(suffix)}</span>` };
    },
    eventDidMount: (arg) => {
      // Unpublished drafts are greyed out, as agreed for the publication legend.
      if (!arg.event.extendedProps.live) {
        arg.el.style.filter = "grayscale(1)";
        arg.el.style.opacity = "0.6";
      }
    },
    eventClick: (arg) => {
      arg.jsEvent.preventDefault();
      if (arg.event.extendedProps.canEdit) {
        window.location.href = arg.event.extendedProps.editUrl;
      }
    },
  };
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character];
  });
}
