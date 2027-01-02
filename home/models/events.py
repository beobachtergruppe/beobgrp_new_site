import hashlib
import logging
import re
import textwrap
from copy import deepcopy
from datetime import date, datetime, timedelta
from functools import cached_property
from html import unescape

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import MaxLengthValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import TextChoices
from django.db.models.fields import BooleanField, CharField, DateTimeField, PositiveIntegerField
from django.dispatch import receiver
from django.utils.dateparse import parse_datetime
from django.utils.formats import date_format
from django.utils.html import strip_tags
from django.utils.text import slugify
from django.utils.timezone import is_naive, localtime, make_aware, now
from wagtail.admin.forms.pages import WagtailAdminPageForm
from wagtail.admin.panels.field_panel import FieldPanel
from wagtail.blocks.field_block import MultipleChoiceBlock
from wagtail.blocks.list_block import ListValue
from wagtail.blocks.stream_block import StreamValue
from wagtail.blocks.struct_block import StructBlock, StructValue
from wagtail.fields import RichTextField, StreamField
from wagtail.models import Page, Site, WorkflowState
from wagtail.rich_text import RichTextMaxLengthValidator
from wagtail.signals import workflow_approved

from beobgrp_site.utils.email import create_email_link
from home.models.common import (
    CommonContextMixin,
    SidebarPromotionMixin,
    create_multi_column_block,
    gen_body_content,
)

logger = logging.getLogger(__name__)


def _get_rich_text_plain_text(value: RichTextField) -> str:
    if not value:
        return ""
    return unescape(strip_tags(str(value))).replace("\xa0", " ").strip()


class EventTypes(TextChoices):
    TALK = "Vortrag", "Vortrag"
    HYBRID = "Hybride Vortrag", "Hybride Vortrag"
    ONLINE = "Online Vortrag", "Online Vortrag"
    OBSERVE = "Beobachtungsabend", "Beobachtungsabend"
    EXCURSION = "Ausflug", "Ausflug"


EVENT_TITLE_MAX_LENGTH = 80
ABSTRACT_MAX_LENGTH = 600


class DurationHoursMinutesField(forms.Field):
    """Shows a duration in minutes as HH:MM and converts HH:MM input back to minutes."""

    widget = forms.TextInput(
        attrs={
            "inputmode": "numeric",
            "pattern": r"(24:00|([01][0-9]|2[0-3]):[0-5][0-9])",
            "placeholder": "HH:MM",
        }
    )

    def prepare_value(self, value):
        if isinstance(value, int):
            return f"{value // 60:02d}:{value % 60:02d}"
        return value

    def to_python(self, value):
        if value in self.empty_values:
            return None
        match = re.fullmatch(r"(\d{2}):(\d{2})", str(value).strip())
        if not match or int(match[2]) > 59 or int(match[1]) > 24:
            raise ValidationError("Die Dauer muss im Format HH:MM angegeben werden.")
        return int(match[1]) * 60 + int(match[2])


class SingleEventForm(WagtailAdminPageForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "duration_minutes" in self.fields:
            self.fields["duration_minutes"] = DurationHoursMinutesField(label="Dauer (HH:MM)", required=True)
        if "event_title" in self.fields:
            self.fields["event_title"].error_messages["max_length"] = (
                f"Titel darf maximal {EVENT_TITLE_MAX_LENGTH} Zeichen lang sein."
            )
        if "abstract" in self.fields:
            abstract_field = self.fields["abstract"]
            abstract_field.max_length = ABSTRACT_MAX_LENGTH
            abstract_field.validators = [
                validator for validator in abstract_field.validators if not isinstance(validator, MaxLengthValidator)
            ]
            abstract_field.validators.append(RichTextMaxLengthValidator(ABSTRACT_MAX_LENGTH))
            abstract_field.error_messages["max_length"] = (
                f"Zusammenfassung darf maximal {ABSTRACT_MAX_LENGTH} Zeichen lang sein."
            )
            # RichTextArea stores max_length in widget.options for the JS character counter
            if hasattr(abstract_field.widget, "options"):
                abstract_field.widget.options["max_length"] = ABSTRACT_MAX_LENGTH
        # Make slug not required at the field level; we generate it in clean()
        if "slug" in self.fields:
            self.fields["slug"].required = False

    def clean(self):
        # Step 1: Handle OBSERVE event default title before any validation
        event_type = self.data.get("event_type")
        event_title = self.data.get("event_title", "")
        start_time = self.data.get("start_time")

        if event_type == EventTypes.OBSERVE and not event_title:
            event_title = _get_default_event_title(event_type)
            # Update form data so super().clean() sees the default title
            if not self.data.get("event_title"):
                self.data = self.data.copy()
                self.data["event_title"] = event_title

        # Step 2: Generate and set title/slug BEFORE calling super().clean()
        # This ensures Wagtail's slug validation sees a valid slug
        generated_slug = None
        if start_time and event_title:
            try:
                generated_title = _get_page_title(start_time, event_title)
                generated_slug = slugify(generated_title)
                if not self.data.get("title"):
                    self.data = self.data.copy()
                    self.data["title"] = generated_title
                    self.data["slug"] = generated_slug
            except ValueError:
                # If generation fails, provide fallback so Wagtail validation doesn't fail
                if not self.data.get("slug"):
                    self.data = self.data.copy()
                    self.data["slug"] = "event"
                    generated_slug = "event"

        # Always ensure slug is set (for OBSERVE events especially)
        if not self.data.get("slug"):
            self.data = self.data.copy()
            # For OBSERVE events with start_time, try to create a meaningful slug
            if event_type == EventTypes.OBSERVE and start_time:
                try:
                    if isinstance(start_time, str):
                        dt = parse_datetime(start_time)
                        if dt and is_naive(dt):
                            dt = make_aware(dt)
                        if dt:
                            slug_base = localtime(dt).strftime("%Y-%m-%d")
                            generated_slug = slugify(f"{slug_base}-beobachtungsabend")
                            self.data["slug"] = generated_slug
                        else:
                            self.data["slug"] = "beobachtungsabend"
                            generated_slug = "beobachtungsabend"
                    else:
                        self.data["slug"] = "beobachtungsabend"
                        generated_slug = "beobachtungsabend"
                except Exception:
                    self.data["slug"] = "beobachtungsabend"
                    generated_slug = "beobachtungsabend"
            else:
                self.data["slug"] = "event"
                generated_slug = "event"
        else:
            generated_slug = self.data.get("slug")

        # Step 3: Now call super().clean() with valid title/slug in place
        cleaned_data = super().clean()

        # Step 4: Ensure slug is in cleaned_data (set unconditionally so it always persists)
        if generated_slug:
            cleaned_data["slug"] = generated_slug

        # Step 5: Perform custom validation on cleaned data
        event_type = cleaned_data.get("event_type")
        event_title = cleaned_data.get("event_title", "")
        referent = cleaned_data.get("referent", "")
        abstract = cleaned_data.get("abstract", "")
        abstract_plain_text = _get_rich_text_plain_text(abstract)

        # For non-OBSERVE events, title, referent, and abstract are required
        if event_type != EventTypes.OBSERVE:
            if not event_title and "event_title" not in self.errors:
                self.add_error(
                    "event_title",
                    "Titel ist erforderlich für diesen Veranstaltungstyp.",
                )
            if not referent:
                self.add_error(
                    "referent",
                    "Referent ist erforderlich für diesen Veranstaltungstyp.",
                )
            if not abstract_plain_text and "abstract" not in self.errors:
                self.add_error(
                    "abstract",
                    "Zusammenfassung ist erforderlich für diesen Veranstaltungstyp.",
                )

        if "action-publish" in self.data and cleaned_data.get("start_time") and cleaned_data.get("duration_minutes"):
            conflicts = find_overlapping_events(
                cleaned_data["start_time"],
                cleaned_data["duration_minutes"],
                exclude_pk=self.instance.pk,
                live_only=True,
            )
            if conflicts:
                self.add_error(
                    "start_time",
                    f"Die Veranstaltung kann nicht veröffentlicht werden. {overlap_message(conflicts)}",
                )

        return cleaned_data


def _get_page_title(start_time, event_title):
    if not start_time:
        raise ValueError("start_time is required to generate page title")
    if not event_title:
        raise ValueError("event_title is required to generate page title")

    if isinstance(start_time, str):
        start_time = parse_datetime(start_time)
        if start_time is None:
            raise ValueError("Cannot parse start_time string")
    if is_naive(start_time):
        start_time = make_aware(start_time)

    formatted_start_time = localtime(start_time).strftime("%Y-%m-%d %H:%M")
    return f"{formatted_start_time} - {event_title}"


def _get_default_event_title(event_type):
    """Get the default event title for a specific event type."""
    if event_type == EventTypes.OBSERVE:
        return "Beobachtungsabend"
    return ""


DURATION_STEP_MINUTES = 15
DURATION_MIN_MINUTES = 15
DURATION_MAX_MINUTES = 24 * 60


def validate_duration_step(value):
    if value % DURATION_STEP_MINUTES:
        raise ValidationError(f"Die Dauer muss in Schritten von {DURATION_STEP_MINUTES} Minuten angegeben werden.")


# Shared by the model field and the calendar actions, so both enforce the same duration rules.
DURATION_VALIDATORS = [
    MinValueValidator(DURATION_MIN_MINUTES, f"Die Dauer muss mindestens {DURATION_MIN_MINUTES} Minuten betragen."),
    MaxValueValidator(DURATION_MAX_MINUTES, "Die Dauer darf höchstens 24 Stunden betragen."),
    validate_duration_step,
]


def validate_duration(minutes):
    for validator in DURATION_VALIDATORS:
        validator(minutes)


def events_on_default_site():
    """Events under the root page of the default Wagtail site, the only events the calendar manages."""
    site = Site.objects.filter(is_default_site=True).select_related("root_page").first()
    if site is None:
        return SingleEvent.objects.none()
    return SingleEvent.objects.descendant_of(site.root_page)


def find_overlapping_events(start, duration_minutes, *, exclude_pk=None, live_only=False):
    """Return default-site events whose interval overlaps [start, start + duration).

    Intervals are half-open, so one event may end exactly when the next one starts.
    """
    end = start + timedelta(minutes=duration_minutes)
    candidates = events_on_default_site().filter(
        start_time__gt=start - timedelta(minutes=DURATION_MAX_MINUTES),
        start_time__lt=end,
    )
    if live_only:
        candidates = candidates.live()
    if exclude_pk is not None:
        candidates = candidates.exclude(pk=exclude_pk)
    return [event for event in candidates if event.start_time + timedelta(minutes=event.duration_minutes) > start]


def overlap_message(events):
    titles = "; ".join(f"{event.title} ({localtime(event.start_time):%d.%m.%Y %H:%M})" for event in events)
    return f"Der Termin überschneidet sich mit: {titles}."


ARCHIVE_PAGE_SLUG = "archiv"
TRASH_PAGE_SLUG = "mülleimer"


def _top_level_page(slug):
    # Created by migration 0028. A missing page is an error, so events are never moved to an unexpected place.
    return Page.get_first_root_node().get_children().get(slug=slug)


class EventActionError(Exception):
    """A rule prevents the requested action. The message is shown to the user."""


def unpublish_event(event, user):
    if not event.permissions_for_user(user).can_unpublish():
        raise PermissionDenied
    if event.live:
        event.unpublish(user=user)


def _move_event_to_top_level(event, slug, user):
    permissions = event.permissions_for_user(user)
    if not permissions.can_move():
        raise PermissionDenied
    if event.live:
        if not permissions.can_unpublish():
            raise PermissionDenied
        event.unpublish(user=user)
    # Reload so the move uses the page's current tree position after unpublishing.
    event = SingleEvent.objects.get(pk=event.pk)
    event.move(_top_level_page(slug), pos="last-child", user=user)
    # Reload again: the move changes url_path, and the in-memory instance still has the old one.
    return SingleEvent.objects.get(pk=event.pk)


def archive_event(event, user):
    return _move_event_to_top_level(event, ARCHIVE_PAGE_SLUG, user)


def move_event_to_trash(event, user):
    return _move_event_to_top_level(event, TRASH_PAGE_SLUG, user)


class EventChangeRequest(models.Model):
    """An unpublish, archive, or delete that waits for approval in the moderation workflow.

    Approving the workflow state publishes the event's latest revision, and then this row's action is applied.
    A moved event needs no row, because its new start time is part of the revision.
    """

    UNPUBLISH = "unpublish"
    ARCHIVE = "archive"
    DELETE = "delete"
    ACTION_CHOICES = [
        (UNPUBLISH, "Veröffentlichung aufheben"),
        (ARCHIVE, "Archivieren"),
        (DELETE, "In den Mülleimer verschieben"),
    ]

    workflow_state = models.OneToOneField(
        "wagtailcore.WorkflowState",
        on_delete=models.CASCADE,
        related_name="event_change_request",
    )
    action = CharField(max_length=10, choices=ACTION_CHOICES)


@receiver(workflow_approved, sender=WorkflowState)
def apply_approved_event_change(sender, instance, user, **kwargs):
    """Apply an approved request as the approver. Wagtail runs this inside the approval transaction,
    so if the approver lacks the rights, the approval is rolled back as well."""
    change = getattr(instance, "event_change_request", None)
    if change is None:
        return
    event = SingleEvent.objects.get(pk=instance.object_id)
    if change.action == EventChangeRequest.UNPUBLISH:
        unpublish_event(event, user)
    elif change.action == EventChangeRequest.ARCHIVE:
        archive_event(event, user)
    else:
        move_event_to_trash(event, user)


class SingleEvent(Page):
    show_in_menus_default = True

    start_time: DateTimeField = DateTimeField()
    event_type: CharField = CharField(choices=EventTypes.choices)
    event_title: CharField = CharField(
        max_length=EVENT_TITLE_MAX_LENGTH,
        default="",
        blank=True,
        error_messages={"max_length": f"Titel darf maximal {EVENT_TITLE_MAX_LENGTH} Zeichen lang sein."},
    )
    location: CharField = CharField(max_length=120, default="Deutsches Museum")
    referent: CharField = CharField(max_length=120, default="", blank=True)
    abstract: RichTextField = RichTextField(max_length=800, default="", blank=True)
    image: models.ForeignKey = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    cancelled: BooleanField = BooleanField(default=False)
    booked_out: BooleanField = BooleanField(default=False)
    needs_reservation: BooleanField = BooleanField(default=True)
    duration_minutes: PositiveIntegerField = PositiveIntegerField(
        default=120,
        validators=DURATION_VALIDATORS,
    )

    content_panels = [
        FieldPanel("event_type", heading="Art der Veranstaltung"),
        FieldPanel("start_time", heading="Zeit"),
        FieldPanel(
            "duration_minutes",
            heading="Dauer (HH:MM)",
            help_text="In 15-Minuten-Schritten, zwischen 00:15 und 24:00",
        ),
        FieldPanel(
            "event_title",
            heading="Titel (optional für Beobachtungsabend)",
            help_text=f"Max. {EVENT_TITLE_MAX_LENGTH} Zeichen",
        ),
        FieldPanel("needs_reservation", heading="Reservierung erforderlich"),
        FieldPanel("cancelled", heading="Abgesagt"),
        FieldPanel("booked_out", heading="Ausgebucht"),
        FieldPanel("location", heading="Ort", help_text="Max. 120 Zeichen"),
        FieldPanel(
            "referent",
            heading="Referent (optional für Beobachtungsabend)",
            help_text="Max. 120 Zeichen",
        ),
        FieldPanel(
            "abstract",
            heading="Zusammenfassung (optional für Beobachtungsabend)",
            help_text=f"Max. {ABSTRACT_MAX_LENGTH} Zeichen",
        ),
        FieldPanel("image", heading="Foto"),
    ]

    def clean(self):
        super().clean()
        # ModelForm validation still calls model.clean() when other fields are
        # invalid, so don't generate a page title from incomplete form data.
        if not isinstance(self.start_time, datetime):
            return

        if isinstance(self.duration_minutes, int):
            conflicts = find_overlapping_events(self.start_time, self.duration_minutes, exclude_pk=self.pk)
            if conflicts:
                raise ValidationError({"start_time": overlap_message(conflicts)})

        event_title = self.event_title
        if self.event_type == EventTypes.OBSERVE and not event_title:
            event_title = _get_default_event_title(EventTypes.OBSERVE)
        if not event_title:
            return

        self.title = _get_page_title(self.start_time, event_title)
        self.slug = slugify(self.title)

    # Keep save() as an additional safety net (e.g. programmatic saves).
    def update_title_and_slug(self):
        try:
            # For OBSERVE events, use default title if event_title is empty
            event_title = self.event_title
            if self.event_type == EventTypes.OBSERVE and not event_title:
                event_title = _get_default_event_title(EventTypes.OBSERVE)

            self.title = _get_page_title(self.start_time, event_title)
            self.slug = slugify(self.title)
        except ValueError as e:
            logger.error(f"Cannot save SingleEvent: {e}")
            raise

    def save(self, *args, **kwargs):
        self.update_title_and_slug()
        super().save(*args, **kwargs)

    @cached_property
    def web_id(self) -> str:
        hash_code = hashlib.sha256(str(self).encode("utf-8")).hexdigest()
        return hash_code[:8]

    @cached_property
    def first_reservation_date(self) -> date:
        return localtime(self.start_time).date() - timedelta(weeks=4)

    @cached_property
    def is_reservable(self) -> bool:
        """
        An event is reservable up to 4 weeks in advance if not cancelled or booked out
        """
        is_open = not self.cancelled and not self.booked_out
        return date.today() >= self.first_reservation_date and is_open

    @cached_property
    def warning_class(self) -> str:
        if self.cancelled or self.booked_out:
            return "not-available"
        return ""

    @cached_property
    def status(self) -> str:
        if self.cancelled:
            return "abgesagt"
        elif self.booked_out:
            return "ausgebucht"
        else:
            return ""

    @cached_property
    def reservation_mailto_link(self) -> str:
        # Build body based on whether event has a real title or just the default
        # Use detailed format only for events with custom titles (not auto-assigned defaults)
        has_custom_title = self.event_title and self.event_title != _get_default_event_title(self.event_type)
        local_start = localtime(self.start_time)
        formatted_start_time = date_format(local_start, r"l, \d\e\n d.m.y")

        if has_custom_title:
            # Detailed format for events with titles (Vortrag, Ausflug, etc.)
            referent_line = (
                f"  {self.referent}\n"
                if self.referent
                and self.event_type
                in [
                    EventTypes.TALK,
                    EventTypes.HYBRID,
                    EventTypes.ONLINE,
                ]
                else ""
            )

            location_line = (
                f"  Ort: {self.location}\n"
                if self.location
                and self.event_type
                in [
                    EventTypes.TALK,
                    EventTypes.HYBRID,
                    EventTypes.OBSERVE,
                    EventTypes.EXCURSION,
                ]
                else ""
            )

            body = textwrap.dedent(f"""
                Liebe Beobachtergruppe,
                
                bitte um Anmeldung zum folgenden {self.event_type}:
                
                  {self.event_title}
                {referent_line}{location_line}
                am {formatted_start_time} um {local_start:%H:%M} Uhr
                
                Name, Vorname: ...
                Anzahl Personen: ...
                
                Mit freundlichen Grüßen
                ...
            """).strip()
        else:
            # Simple inline format for events without custom titles (e.g., Beobachtungsabend)
            location_str = f"im {self.location}" if self.location else ""
            reservation_request = (
                f"bitte um Anmeldung zum {self.event_type} {location_str} am "
                f"{formatted_start_time} um {local_start:%H:%M} Uhr."
            )
            body = textwrap.dedent(f"""
                Liebe Beobachtergruppe,
                
                {reservation_request}
                
                Name, Vorname: ...
                Anzahl Personen: ...
                
                Mit freundlichen Grüßen
                ...
            """).strip()

        # Build subject with event type
        subject_prefix = f"{self.event_type} am {local_start:%d.%m.%y}"
        subject = (
            f"Anmeldung für {subject_prefix} ({self.event_title})"
            if has_custom_title
            else f"Anmeldung für {subject_prefix}"
        )

        return create_email_link(
            email_address="reservierung@beobachtergruppe.de",
            subject=subject,
            body=body,
        )

    base_form_class = SingleEventForm


class EventListBlock(StructBlock):
    event_type = MultipleChoiceBlock(
        choices=EventTypes.choices,
        required=False,
        label="Art der Veranstaltung",
        help_text="Liste von Veranstaltungen",
    )

    def get_context(self, value, parent_context=None):
        context = super().get_context(value, parent_context)

        if parent_context is not None:
            # Get the current page (parent page)
            parent_page = parent_context["page"]

            # Query child pages of the parent that are of type SingleEvent
            event_types = value.get("event_type")
            if isinstance(event_types, str):
                event_types = [event_types]

            events_qs = SingleEvent.objects.child_of(parent_page).live().filter(start_time__gte=now())
            if event_types:
                events_qs = events_qs.filter(event_type__in=event_types)
            events = events_qs.order_by("start_time")

            # Add events to the context
            context["events"] = events

        return context

    class Meta:
        template = "blocks/event_list_block.html"  # Template for rendering the block


blocks_for_event_body = deepcopy(gen_body_content)
blocks_for_event_body.append(("event_list", EventListBlock()))


def page_shows_event_list(page):
    """True if the page body contains an event list block, also inside a layout.

    Only such pages show their child events, so only they can be parents for calendar events.
    """
    return _contains_event_list(page.body)


def _contains_event_list(value):
    if isinstance(value, StreamValue):
        return any(child.block_type == "event_list" or _contains_event_list(child.value) for child in value)
    if isinstance(value, StructValue):
        return any(_contains_event_list(item) for item in value.values())
    if isinstance(value, ListValue):
        return any(_contains_event_list(item) for item in value)
    return False


class EventPage(CommonContextMixin, SidebarPromotionMixin, Page):
    body = StreamField(
        [
            *blocks_for_event_body,
            (
                "multi_column",
                create_multi_column_block(content_blocks=blocks_for_event_body)(),
            ),
        ],
        default=[],
    )

    content_panels = Page.content_panels + [FieldPanel("body", heading="Inhalt")]
    promote_panels = SidebarPromotionMixin.promote_panels

    subpage_types = ["home.SingleEvent", "home.EventPage", "home.GalleryPage"]
