from __future__ import annotations

import re
from html import unescape
from typing import TYPE_CHECKING

from django import forms
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import DateField
from django.db.models.functions import Cast, Coalesce
from django.utils.html import strip_tags
from django.utils.text import slugify
from wagtail.admin.panels.field_panel import FieldPanel
from wagtail.blocks import Block, PageChooserBlock, StreamBlock
from wagtail.blocks.field_block import (
    CharBlock,
    ChoiceBlock,
    IntegerBlock,
    RichTextBlock,
    URLBlock,
)
from wagtail.blocks.struct_block import StructBlock, StructBlockValidationError
from wagtail.documents.blocks import DocumentChooserBlock
from wagtail.images.blocks import ImageChooserBlock

if TYPE_CHECKING:
    from django.http import HttpRequest


class VideoDocumentChooserBlock(DocumentChooserBlock):
    """
    A DocumentChooserBlock restricted to GIF and video file types.
    Raises a validation error if the chosen document is not a supported format.
    """

    ALLOWED_EXTENSIONS = (".gif", ".mp4", ".webm", ".ogg", ".ogv")

    def clean(self, value):
        document = super().clean(value)
        if document is not None:
            name = document.file.name.lower()
            if not any(name.endswith(ext) for ext in self.ALLOWED_EXTENSIONS):
                raise forms.ValidationError(
                    "Nur GIF- und Videodateien sind erlaubt (GIF, MP4, WebM, Ogg). "
                    f"Die Datei '{document.title}' hat ein ungültiges Format."
                )
        return document


def generate_anchor_id(text: str) -> str:
    """
    Generate an anchor ID from text following the 'block-*' convention.

    Args:
        text: The heading text to convert to an anchor ID

    Returns:
        A slugified anchor ID with 'block-' prefix
    """
    slug = slugify(text)
    return f"block-{slug}"


class HeadingBlock(CharBlock):
    """
    Custom heading block that generates anchor IDs automatically.
    """

    def get_context(self, value, parent_context=None):
        context = super().get_context(value, parent_context)
        context["anchor_id"] = generate_anchor_id(value)
        return context

    class Meta:
        template = "blocks/heading_block.html"


class LinkBlock(StructBlock):
    """
    A flexible link block that supports both internal and external links.
    """

    link_type = ChoiceBlock(
        choices=[
            ("none", "Kein Link"),
            ("internal", "Interne Seite"),
            ("external", "Externe URL"),
        ],
        default="none",
        label="Link-Typ",
    )
    internal_page = PageChooserBlock(
        required=False,
        label="Interne Seite",
        help_text="Wählen Sie eine Seite aus dieser Website",
    )
    external_url = URLBlock(
        required=False,
        label="Externe URL",
        help_text="Geben Sie eine vollständige URL ein (z.B. https://example.com)",
    )

    def clean(self, value):
        """
        Validate that when link_type is not 'none', the corresponding URL is provided.
        """
        errors = {}

        if isinstance(value, dict):
            link_type = value.get("link_type")
            internal_page = value.get("internal_page")
            external_url = value.get("external_url")

            # If link_type is 'internal', internal_page must be provided
            if link_type == "internal" and not internal_page:
                errors["internal_page"] = ValidationError(
                    'Bitte wählen Sie eine Seite aus, wenn Sie "Interne Seite" als Link-Typ ausgewählt haben.'
                )

            # If link_type is 'external', external_url must be provided
            if link_type == "external" and not external_url:
                errors["external_url"] = ValidationError(
                    'Bitte geben Sie eine URL ein, wenn Sie "Externe URL" als Link-Typ ausgewählt haben.'
                )

            # If link_type is None and a link is provided
            if link_type is None and (internal_page or external_url):
                errors["link_type"] = ValidationError(
                    "Bitte wählen Sie einen Link-Typ aus, wenn Sie einen Link angeben."
                )

        if errors:
            raise StructBlockValidationError(errors)

        return super().clean(value)

    class Meta:  # type: ignore[misc]
        icon = "link"
        label = "Link"


class ImageWithCaptionBlock(StructBlock):
    image = ImageChooserBlock(label="Bild")
    caption = RichTextBlock(
        required=False,
        label="Bildunterschrift",
        help_text="Optional formatted text to display with the image",
    )
    caption_position = ChoiceBlock(
        choices=[
            ("top", "Oben"),
            ("bottom", "Unten"),
            ("left", "Links"),
            ("right", "Rechts"),
        ],
        default="bottom",
        label="Position der Bildunterschrift",
    )
    relative_size = ChoiceBlock(
        choices=[
            ("1", "100 %"),
            ("1/2", "50 %"),
            ("1/4", "25 %"),
        ],
        default="1",
        label="Relative Größe",
        help_text=(
            "Die relative Größe gilt nur auf Desktop-Geräten. "
            "Auf mobilen Geräten wird die volle verfügbare Breite genutzt."
        ),
    )

    link = LinkBlock(
        label="Optional Link",
        help_text="Optionaler Link für das Bild (interne Seite oder externe URL)",
    )

    class Meta:  # type: ignore[misc]
        icon = "image"
        label = "Bild mit Bildunterschrift"
        template = "blocks/image_with_caption.html"


class VideoWithCaptionBlock(StructBlock):
    """
    A block for displaying animated GIFs and videos with captions.
    Images are handled separately by ImageWithCaptionBlock.
    """

    MEDIA_TYPE_CHOICES = [
        ("gif", "Animiertes GIF"),
        ("video", "Videodatei"),
    ]

    media_file = VideoDocumentChooserBlock(
        label="Datei",
        help_text="Video (MP4, WebM, Ogg) oder animiertes GIF",
    )
    media_type = ChoiceBlock(
        choices=MEDIA_TYPE_CHOICES,
        default="video",
        label="Medientyp",
    )
    media_alt_text = CharBlock(
        required=False,
        max_length=255,
        label="Alt-Text",
        help_text="Beschreibung für Barrierefreiheit (wird nicht angezeigt, aber von Screenreadern gelesen)",
    )
    caption = RichTextBlock(
        required=False,
        label="Beschriftung",
    )
    caption_position = ChoiceBlock(
        choices=[
            ("top", "Oben"),
            ("bottom", "Unten"),
            ("left", "Links"),
            ("right", "Rechts"),
        ],
        default="bottom",
        label="Position der Beschriftung",
    )
    relative_size = ChoiceBlock(
        choices=[
            ("1", "100 %"),
            ("1/2", "50 %"),
            ("1/4", "25 %"),
        ],
        default="1",
        label="Relative Größe",
        help_text=(
            "Die relative Größe gilt nur auf Desktop-Geräten. "
            "Auf mobilen Geräten wird die volle verfügbare Breite genutzt."
        ),
    )
    link = LinkBlock(
        label="Optionaler Link",
        help_text="Optionaler Link für das Medium (interne Seite oder externe URL)",
    )
    autoplay = ChoiceBlock(
        choices=[
            ("true", "Ja"),
            ("false", "Nein"),
        ],
        default="false",
        label="Autoplay",
        help_text="Nur für Videos und animierte GIFs",
    )
    loop = ChoiceBlock(
        choices=[
            ("true", "Ja"),
            ("false", "Nein"),
        ],
        default="true",
        label="Schleife",
        help_text="Nur für Videos und animierte GIFs",
    )

    def clean(self, value):
        result = super().clean(value)
        document = result.get("media_file")
        media_type = result.get("media_type")
        if document is not None and media_type is not None:
            is_gif = document.file.name.lower().endswith(".gif")
            if is_gif and media_type != "gif":
                raise StructBlockValidationError(
                    block_errors={
                        "media_type": forms.ValidationError(
                            "Die hochgeladene Datei ist ein GIF. Bitte wähle 'Animiertes GIF' als Medientyp."
                        )
                    }
                )
            if not is_gif and media_type == "gif":
                raise StructBlockValidationError(
                    block_errors={
                        "media_type": forms.ValidationError(
                            "Die hochgeladene Datei ist kein GIF. Bitte wähle 'Videodatei' als Medientyp."
                        )
                    }
                )
        return result

    class Meta:  # type: ignore[misc]
        icon = "media"
        label = "Video / Animiertes GIF mit Beschriftung"
        template = "blocks/video_with_caption.html"


_HEADING_HTML_RE = re.compile(r"<h[1-6]\b[^>]*>.*?</h[1-6]>", re.IGNORECASE | re.DOTALL)


def _plain_text(value) -> str:
    if value is None:
        return ""
    # Rich-text headings (e.g. h4 inside a paragraph) must not leak into previews.
    html = _HEADING_HTML_RE.sub(" ", str(value))
    text = unescape(strip_tags(html)).replace("\xa0", " ")
    return " ".join(text.split())


def _first_stream_image(stream_value):
    for block in stream_value or []:
        block_type = getattr(block, "block_type", None)
        value = getattr(block, "value", None)
        if block_type == "image":
            return value
        if block_type == "image_with_caption":
            image = value.get("image") if value else None
            if image:
                return image
        if block_type == "multi_column":
            image = _first_stream_image(value.get("content", []) if value else [])
            if image:
                return image
    return None


def _first_stream_text(stream_value, block_types: set[str]) -> str:
    for block in stream_value or []:
        block_type = getattr(block, "block_type", None)
        value = getattr(block, "value", None)
        if block_type in block_types:
            text = _plain_text(value)
            if text:
                return text
        elif block_type == "multi_column" and value:
            text = _first_stream_text(value.get("content", []), block_types)
            if text:
                return text
    return ""


def _stream_caption_text(stream_value) -> str:
    text_parts = []
    for block in stream_value or []:
        block_type = getattr(block, "block_type", None)
        value = getattr(block, "value", None)
        if block_type in {"image_with_caption", "video_with_caption"} and value:
            text = _plain_text(value.get("caption"))
            if text:
                text_parts.append(text)
        elif block_type == "multi_column" and value:
            text = _stream_caption_text(value.get("content", []))
            if text:
                text_parts.append(text)
    return " ".join(text_parts)


def _page_preview_image(page):
    image = _first_stream_image(getattr(page, "body", None))
    if image:
        return image
    for field_name in ("image", "photo", "thumbnail", "cover_image", "sidebar_icon"):
        image = getattr(page, field_name, None)
        if image:
            return image
    return None


def _page_preview_title(page) -> str:
    body = getattr(page, "body", None)
    return _first_stream_text(body, {"h1", "h2", "h3"}) or page.title


def _page_preview_text(page) -> str:
    body = getattr(page, "body", None)
    text = _first_stream_text(body, {"paragraph"}) or _stream_caption_text(body)
    if text:
        return text
    for field_name in ("abstract", "description"):
        text = _plain_text(getattr(page, field_name, None))
        if text:
            return text
    return ""


class BlogListBlock(StructBlock):
    excerpt_length = IntegerBlock(
        min_value=1,
        max_value=200,
        default=200,
        label="Anzahl der Zeichen",
        help_text="Länge des Textauszugs (maximal 200 Zeichen)",
    )

    def get_context(self, value, parent_context=None):
        context = super().get_context(value, parent_context)
        parent_page = parent_context.get("page") if parent_context else None
        if parent_page is None:
            context["blog_entries"] = []
            return context

        from home.models.home_page import HomePage

        try:
            excerpt_length = int(value.get("excerpt_length", 200))
        except AttributeError, TypeError, ValueError:
            excerpt_length = 200
        excerpt_length = min(max(excerpt_length, 1), 200)

        child_pages = (
            HomePage.objects.child_of(parent_page)
            .live()
            .public()
            .annotate(
                effective_publication_date=Coalesce(
                    "publication_date",
                    Cast("first_published_at", output_field=DateField()),
                    output_field=DateField(),
                )
            )
            .order_by("-effective_publication_date", "-first_published_at", "-pk")
        )

        entries = []
        for page in child_pages:
            text = _page_preview_text(page)
            is_truncated = len(text) > excerpt_length
            excerpt = text[:excerpt_length].rstrip()
            if is_truncated:
                excerpt += "..."
            entries.append(
                {
                    "page": page,
                    "title": _page_preview_title(page),
                    "image": _page_preview_image(page),
                    "excerpt": excerpt,
                    "is_truncated": is_truncated,
                }
            )

        context["blog_entries"] = entries
        return context

    class Meta:
        icon = "list-ul"
        label = "Blog-Liste"
        template = "blocks/blog_list_block.html"


def create_multi_column_block(content_blocks=None):
    """
    Factory function to create a MultiColumnBlock class with configurable content blocks.

    This function returns a StructBlock class that allows nesting multiple blocks in a
    configurable multi-column layout. Content blocks can be arranged in 1, 2, 4, or 8 columns.

    Args:
        content_blocks: A list of (name, block) tuples, like gen_body_content.
                       If None, will use a minimal set of basic blocks.

    Returns:
        A configured MultiColumnBlock StructBlock class (not an instance)

    Example usage:
        MultiColumnBlockClass = create_multi_column_block(content_blocks=gen_body_content)
    """
    if content_blocks is None:
        # Fallback to basic blocks if none provided
        content_blocks = [
            ("paragraph", RichTextBlock(features=["bold", "italic", "link"])),
            ("image", ImageChooserBlock()),
        ]

    class MultiColumnBlock(StructBlock):
        max_columns = ChoiceBlock(
            choices=[("1", "1 Spalte"), ("2", "2 Spalten"), ("4", "4 Spalten")],
            default="1",
            label="Maximale Anzahl von Spalten",
            help_text="Die Anzahl der Spalten für das Layout",
        )
        min_columns = ChoiceBlock(
            choices=[("1", "1 Spalte"), ("2", "2 Spalten"), ("4", "4 Spalten")],
            default="1",
            label="Minimale Anzahl von Spalten",
            help_text="Die Mindestanzahl von Spalten auch auf mobilen Geräten",
        )
        width = ChoiceBlock(
            choices=[
                ("full", "Volle Breite"),
                ("half", "1/2 Breite (auf Desktop)"),
                ("quarter", "1/4 Breite (auf Desktop)"),
            ],
            default="full",
            label="Breite des Blocks",
            help_text="Auf mobilen Geräten wird immer die volle Breite verwendet",
        )
        content = StreamBlock(content_blocks, label="Inhalt")

        def clean(self, value):
            """
            Validate that min_columns is not greater than max_columns.
            """
            errors = {}

            if isinstance(value, dict):
                min_cols = value.get("min_columns")
                max_cols = value.get("max_columns")

                # Convert string values to integers for comparison
                try:
                    min_val = int(min_cols) if min_cols else 1
                    max_val = int(max_cols) if max_cols else 1

                    if min_val > max_val:
                        errors["min_columns"] = ValidationError(
                            "Die minimale Anzahl von Spalten kann nicht größer als die maximale Anzahl sein."
                        )
                except ValueError, TypeError:
                    pass

            if errors:
                raise StructBlockValidationError(errors)

            return super().clean(value)

        class Meta:  # type: ignore[misc]
            icon = "columns"
            label = "Multi-Spalten-Layout"
            template = "blocks/multi_column_block.html"

    return MultiColumnBlock


gen_body_content: list[tuple[str, Block]] = [
    ("h1", HeadingBlock(form_classname="h1", label="Kopfzeile 1")),
    ("h2", HeadingBlock(form_classname="h2", label="Kopfzeile 2")),
    ("h3", HeadingBlock(form_classname="h3", label="Kopfzeile 3")),
    (
        "paragraph",
        RichTextBlock(
            features=[
                "anchor-identifier",
                "h4",
                "h5",
                "bold",
                "italic",
                "link",
                "ol",
                "ul",
                "document-link",
                "image",
                "embed",
            ]
        ),
    ),
    ("image", ImageChooserBlock()),
    ("image_with_caption", ImageWithCaptionBlock()),
    ("video_with_caption", VideoWithCaptionBlock()),
]


class CommonContextMixin:
    """
    Mixin for pages that can have events.
    This mixin should be used with Wagtail Page classes.
    """

    def _get_upcoming_events(self):
        from django.utils.timezone import now

        from home.models.events import SingleEvent

        return (
            SingleEvent.objects.live()  # type: ignore[attr-defined]
            .public()
            .filter(start_time__gte=now())  # Match events at or after the current time
            .order_by("start_time")[:2]
        )

    def _get_sidebar_pages(self):
        """Get all pages that should be promoted in the sidebar."""
        from home.models import (
            EventPage,
            GalleryIndexPage,
            GalleryPage,
            HomePage,
        )

        # Collect all pages from all models that have show_in_sidebar=True
        pages = (
            list(HomePage.objects.live().public().filter(show_in_sidebar=True))
            + list(EventPage.objects.live().public().filter(show_in_sidebar=True))
            + list(GalleryIndexPage.objects.live().public().filter(show_in_sidebar=True))
            + list(GalleryPage.objects.live().public().filter(show_in_sidebar=True))
        )

        # Sort by latest revision (most recently modified first)
        pages.sort(
            key=lambda p: p.latest_revision_created_at or p.first_published_at,
            reverse=True,
        )
        return pages

    def get_anchors(self) -> list[tuple[str, str]]:
        """
        Extract all anchors from this page's StreamField content.
        Returns a list of tuples: (anchor_id, heading_text)
        Only includes anchors matching the 'block-*' pattern from h1, h2, h3 blocks.
        """
        anchors = []

        # Check if the page has a 'body' StreamField
        if hasattr(self, "body"):
            for block in self.body:  # type: ignore[attr-defined]
                if block.block_type in ["h1", "h2", "h3"]:
                    heading_text = str(block.value)
                    anchor_id = generate_anchor_id(heading_text)
                    anchors.append((anchor_id, heading_text))

        return anchors

    def get_context(self, request: HttpRequest, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)  # type: ignore[misc]
        context["upcoming_events"] = self._get_upcoming_events()
        context["sidebar_pages"] = self._get_sidebar_pages()
        return context


class SidebarPromotionMixin(models.Model):
    """
    Abstract mixin model for pages that can be promoted in the sidebar.
    Adds fields to control whether a page appears in the sidebar and how it's displayed.
    """

    show_in_menus_default = True

    show_in_sidebar = models.BooleanField(
        default=False,
        help_text="Wenn aktiviert, wird diese Seite mit einem Link im Seitenbalken angezeigt.",
    )

    show_sidebar_on_mobile = models.BooleanField(
        default=False,
        help_text="Wenn aktiviert, wird der Seitenbalken auf mobilen Geräten oben auf der Seite angezeigt.",
    )

    sidebar_text = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Text, der im Seitenbalken angezeigt werden soll. Wenn leer, wird der Seitentitel verwendet.",
    )

    sidebar_icon = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text=(
            "Optionales Symbolbild für den Seitenbalken. Wird auch als Vorschaubild "
            "in der Blog-Liste verwendet, wenn die Seite kein eigenes Bild enthält."
        ),
    )

    def get_sidebar_text(self) -> str:
        """Return the sidebar text, defaulting to page title if empty."""
        return self.sidebar_text or self.title  # type: ignore[attr-defined]

    promote_panels = [
        FieldPanel("slug"),
        FieldPanel("seo_title"),
        FieldPanel("search_description"),
        FieldPanel("show_in_menus", heading="Im Menü anzeigen"),
        FieldPanel("show_in_sidebar", heading="Im Seitenbalken anzeigen"),
        FieldPanel(
            "show_sidebar_on_mobile",
            heading="Seitenbalken auf mobilen Geräten anzeigen",
        ),
        FieldPanel(
            "sidebar_text",
            heading="Seitenbalken-Text",
            help_text="Leer lassen, um den Seitentitel zu verwenden",
        ),
        FieldPanel("sidebar_icon", heading="Seitenbalken-Symbol"),
    ]

    class Meta:
        abstract = True
