// Source for home/static/js/event_calendar.js. Rebuild with `npm run build:calendar`.
import "temporal-polyfill/global";
import "@fullcalendar/web-component/skeleton.styles";
import "@fullcalendar/web-component/themes/classic/theme.styles";
import classicPaletteCss from "@fullcalendar/web-component/themes/classic/palette.css";
import "@fullcalendar/web-component/global";
import classicTheme from "@fullcalendar/web-component/themes/classic";
import dayGridPlugin from "@fullcalendar/web-component/daygrid";
import interactionPlugin from "@fullcalendar/web-component/interaction";
import deLocale from "@fullcalendar/web-component/locales/de";

const COPY_KEY = "eventCalendar.copiedEventId";
const MOVE_KEY = "eventCalendar.movedEvent";
const NOTICE_KEY = "eventCalendar.notice";
const MODERATION_NOTICE = "Die Änderung wurde zur Moderation eingereicht. Sie wirkt erst nach Freigabe.";
const PENDING_LABELS = {
  move: "Verschiebung angefragt",
  archive: "Archivierung angefragt",
  delete: "Löschung angefragt",
  unpublish: "Veröffentlichung aufheben angefragt",
  edit: "Änderung angefragt",
};
const SELECTED_SHADOW = "0 0 0 3px #ffc107, 0 0 0 5px #003366";
const SCROLL_MARGIN = 16;
let selectedEvent = null;
let highlightedElements = [];

const palette = new CSSStyleSheet();
palette.replaceSync(classicPaletteCss);
document.adoptedStyleSheets = [...document.adoptedStyleSheets, palette];

const calendarElement = document.querySelector("full-calendar[data-events-url]");

if (calendarElement) {
  const eventsUrl = calendarElement.dataset.eventsUrl;

  calendarElement.options = {
    plugins: [classicTheme, dayGridPlugin, interactionPlugin],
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
      const props = arg.event.extendedProps;
      // Cancelled takes precedence over booked out, so each event has one colour.
      const style = props.cancelled
        ? "color: #cc0000; text-decoration: line-through;"
        : props.bookedOut
          ? "color: #0055cc; text-decoration: line-through;"
          : "";
      const suffix = props.pendingRequest
        ? ` (${PENDING_LABELS[props.pendingRequest.kind] || "Änderung angefragt"})`
        : props.hasUnpublishedChanges
          ? " (ungeprüfte Änderungen)"
          : "";
      return { html: `<span style="${style}">${escapeHtml(eventLabel(props))}</span>${escapeHtml(suffix)}` };
    },
    eventDidMount: (arg) => {
      const props = arg.event.extendedProps;
      const states = [props.cancelled && "Abgesagt", props.bookedOut && "Ausgebucht"].filter(Boolean);
      if (states.length) {
        arg.el.title = states.join(", ");
      }
      // Unpublished drafts are greyed out, as agreed for the publication legend.
      if (!props.live) {
        arg.el.style.filter = "grayscale(1)";
        arg.el.style.opacity = "0.6";
      }
      // A change waiting for moderation is shown with a dashed outline at its requested time.
      if (props.pendingRequest) {
        arg.el.style.outline = "2px dashed #b35900";
      }
      // Re-mounted elements (e.g. after changing month) keep the highlight of the selected event.
      if (selectedEvent && arg.event.id === selectedEvent.id) {
        highlightElement(arg.el);
      }
    },
    eventClick: (arg) => {
      arg.jsEvent.preventDefault();
      clearHighlights();
      highlightElement(arg.el);
      selectEvent(arg.event);
      revealSelection(arg.el);
    },
    dateClick: (arg) => {
      if (sessionStorage.getItem(MOVE_KEY)) {
        moveToDate(arg.dateStr.slice(0, 10));
      } else if (sessionStorage.getItem(COPY_KEY)) {
        pasteCopiedEvent(arg.dateStr);
      } else {
        openCreateDialog(arg.dateStr.slice(0, 10));
      }
    },
  };
  setupActions();
  refreshPendingBanners();
  showStoredNotice();
}

function element(id) {
  return document.getElementById(id);
}

function highlightElement(el) {
  el.style.boxShadow = SELECTED_SHADOW;
  el.style.fontWeight = "bold";
  highlightedElements.push(el);
}

function clearHighlights() {
  for (const el of highlightedElements) {
    el.style.boxShadow = "";
    el.style.fontWeight = "";
  }
  highlightedElements = [];
}

// The action box sits above the calendar. Scroll its scroll container so that the box and the selected event
// are both visible when they fit in the viewport; otherwise keep the selected event visible.
function revealSelection(el) {
  const box = element("event-calendar-actions");
  const scroller = scrollParent(box);
  const view = scroller === document.scrollingElement ? { top: 0, bottom: window.innerHeight } : scroller.getBoundingClientRect();
  const actions = box.getBoundingClientRect();
  const event = el.getBoundingClientRect();
  const fits = event.bottom - actions.top <= view.bottom - view.top - 2 * SCROLL_MARGIN;
  if (fits && actions.top >= view.top && event.bottom <= view.bottom) {
    return;
  }
  const delta = fits
    ? actions.top - view.top - SCROLL_MARGIN
    : Math.max(0, event.bottom - view.bottom + SCROLL_MARGIN);
  scroller.scrollBy({ top: delta, behavior: "smooth" });
}

function scrollParent(node) {
  for (let el = node.parentElement; el; el = el.parentElement) {
    const { overflowY } = getComputedStyle(el);
    if (/(auto|scroll)/.test(overflowY) && el.scrollHeight > el.clientHeight) {
      return el;
    }
  }
  return document.scrollingElement;
}

function showMessage(text) {
  element("event-calendar-message").textContent = text;
}

function csrfToken() {
  return document.querySelector("[name=csrfmiddlewaretoken]")?.value ?? "";
}

async function runAction(eventId, action, payload = {}) {
  const response = await fetch(`${calendarElement.dataset.eventsUrl}${eventId}/${action}/`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || `Die Aktion ist fehlgeschlagen (${response.status}).`);
  }
  return response.json();
}

// The page reloads after an action, so a moderation notice is kept until the next load.
function reloadWithNotice(requested) {
  if (requested) {
    sessionStorage.setItem(NOTICE_KEY, MODERATION_NOTICE);
  }
  window.location.reload();
}

function showStoredNotice() {
  const notice = sessionStorage.getItem(NOTICE_KEY);
  if (notice) {
    sessionStorage.removeItem(NOTICE_KEY);
    showMessage(notice);
  }
}

function runSelectedAction(action) {
  const requested = selectedEvent.needsModeration;
  runAction(selectedEvent.id, action)
    .then(() => reloadWithNotice(requested))
    .catch((error) => showMessage(error.message));
}

function selectEvent(event) {
  const props = event.extendedProps;
  selectedEvent = { id: event.id, ...props };
  element("event-calendar-selected").textContent = eventLabel(props);
  element("event-calendar-actions").hidden = false;
  const edit = element("event-calendar-edit");
  edit.hidden = !props.canEdit;
  edit.href = props.editUrl;
  for (const button of document.querySelectorAll("[data-event-action]")) {
    const allowed = {
      move: props.canMove,
      copy: props.canCopy,
      unpublish: props.canUnpublish,
      archive: props.canArchive,
      delete: props.canArchive,
    }[button.dataset.eventAction];
    button.hidden = !allowed;
  }
  showMessage(pendingMessage(props));
}

function pendingMessage(props) {
  const pending = props.pendingRequest;
  if (!pending) {
    return "";
  }
  if (pending.kind === "move") {
    return `Verschiebung von ${formatDateTime(pending.originalStart)} auf ${formatDateTime(props.start)} angefragt. Wartet auf Moderation.`;
  }
  return `${PENDING_LABELS[pending.kind] || "Änderung angefragt"}. Wartet auf Moderation.`;
}

function formatDateTime(iso) {
  return new Date(iso).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" });
}

function setupActions() {
  for (const button of document.querySelectorAll("[data-event-action]")) {
    button.addEventListener("click", () => {
      const action = button.dataset.eventAction;
      if (action === "move") {
        startMove();
      } else if (action === "copy") {
        startCopy();
      } else if (action === "archive") {
        const question = selectedEvent.needsModeration
          ? "Die Archivierung wird zur Moderation eingereicht und wirkt erst nach Freigabe. Fortfahren?"
          : "Die Veranstaltung wird archiviert und aus dem Kalender entfernt. Fortfahren?";
        if (window.confirm(question)) {
          runSelectedAction("archive");
        }
      } else if (action === "delete") {
        const question = selectedEvent.needsModeration
          ? "Das Verschieben in den Mülleimer wird zur Moderation eingereicht und wirkt erst nach Freigabe. Fortfahren?"
          : "Die Veranstaltung wird in den Mülleimer verschoben. Fortfahren?";
        if (window.confirm(question)) {
          runSelectedAction("delete");
        }
      } else if (action === "unpublish" && selectedEvent.needsModeration) {
        if (window.confirm("Die Veröffentlichung wird zur Moderation eingereicht und wirkt erst nach Freigabe. Fortfahren?")) {
          runSelectedAction("unpublish");
        }
      } else {
        runSelectedAction(action);
      }
    });
  }
  element("event-calendar-cancel-paste").addEventListener("click", cancelPending);
  element("event-calendar-cancel-move").addEventListener("click", cancelPending);
  element("event-calendar-create-cancel").addEventListener("click", () => {
    element("event-calendar-create-dialog").close();
  });
  element("event-calendar-create-form").addEventListener("submit", (event) => {
    event.preventDefault();
    createEvent(event.currentTarget);
  });
}

function showCreateMessage(text) {
  element("event-calendar-create-message").textContent = text;
}

function openCreateDialog(dateStr) {
  const form = element("event-calendar-create-form");
  form.reset();
  const [year, month, day] = dateStr.split("-");
  element("event-calendar-create-date").textContent = `${day}.${month}.${year}`;
  element("event-calendar-create-date").dataset.date = dateStr;
  showCreateMessage("");

  const parentSelect = element("event-calendar-create-parent");
  parentSelect.replaceChildren();
  fetch(`${calendarElement.dataset.eventsUrl}uebergeordnet/`, { credentials: "same-origin" })
    .then((response) => response.json())
    .then((pages) => {
      for (const page of pages) {
        parentSelect.append(new Option(page.title, page.id));
      }
      if (pages.length === 0) {
        showCreateMessage("Sie dürfen unter keiner Veranstaltungsseite Veranstaltungen anlegen.");
      }
    })
    .catch(() => showCreateMessage("Die Seiten konnten nicht geladen werden."));
  element("event-calendar-create-dialog").showModal();
}

function durationMinutes(value) {
  const match = /^(\d{2}):(\d{2})$/.exec(value);
  return match ? Number(match[1]) * 60 + Number(match[2]) : null;
}

function createEvent(form) {
  const minutes = durationMinutes(form.elements.duration.value);
  if (minutes === null || minutes < 15 || minutes > 1440 || minutes % 15 !== 0) {
    showCreateMessage("Die Dauer muss zwischen 00:15 und 24:00 liegen und in 15-Minuten-Schritten angegeben werden.");
    return;
  }
  const payload = {
    date: element("event-calendar-create-date").dataset.date,
    parent: Number(form.elements.parent.value),
    event_type: form.elements.event_type.value,
    event_title: form.elements.event_title.value,
    time: form.elements.time.value,
    duration_minutes: minutes,
  };
  fetch(`${calendarElement.dataset.eventsUrl}neu/`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
    body: JSON.stringify(payload),
  })
    .then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.error || `Die Veranstaltung konnte nicht angelegt werden (${response.status}).`);
      }
      window.location.href = data.editUrl;
    })
    .catch((error) => showCreateMessage(error.message));
}

function pasteCopiedEvent(dateStr) {
  const sourceId = sessionStorage.getItem(COPY_KEY);
  runAction(sourceId, "copy", { date: dateStr })
    .then(() => {
      sessionStorage.removeItem(COPY_KEY);
      window.location.reload();
    })
    .catch((error) => showMessage(error.message));
}

function startMove() {
  sessionStorage.removeItem(COPY_KEY);
  sessionStorage.setItem(
    MOVE_KEY,
    JSON.stringify({ id: selectedEvent.id, live: selectedEvent.live, needsModeration: selectedEvent.needsModeration }),
  );
  refreshPendingBanners();
  showMessage("");
}

function startCopy() {
  sessionStorage.removeItem(MOVE_KEY);
  sessionStorage.setItem(COPY_KEY, selectedEvent.id);
  refreshPendingBanners();
  showMessage("");
}

function cancelPending() {
  sessionStorage.removeItem(COPY_KEY);
  sessionStorage.removeItem(MOVE_KEY);
  refreshPendingBanners();
}

function refreshPendingBanners() {
  element("event-calendar-paste").hidden = !sessionStorage.getItem(COPY_KEY);
  element("event-calendar-move-pending").hidden = !sessionStorage.getItem(MOVE_KEY);
}

function moveToDate(dateStr) {
  const pending = JSON.parse(sessionStorage.getItem(MOVE_KEY));
  // Moving a live event changes the public site, so the editor confirms first.
  // Without publish rights, the move is sent to moderation and applies only after approval.
  const requested = pending.live && pending.needsModeration;
  if (pending.live) {
    const question = requested
      ? "Die Veranstaltung ist veröffentlicht. Die Verschiebung wird zur Moderation eingereicht und wirkt erst nach Freigabe. Fortfahren?"
      : "Die Veranstaltung ist veröffentlicht. Am neuen Tag wird sie sofort veröffentlicht. Fortfahren?";
    if (!window.confirm(question)) {
      return;
    }
  }
  runAction(pending.id, "move", { date: dateStr, confirmed: pending.live })
    .then(() => {
      sessionStorage.removeItem(MOVE_KEY);
      reloadWithNotice(requested);
    })
    .catch((error) => showMessage(error.message));
}

function eventLabel(props) {
  return props.eventTitle ? `${props.eventType}: ${props.eventTitle}` : props.eventType;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character];
  });
}
