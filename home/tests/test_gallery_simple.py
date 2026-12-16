"""
Simplified tests for Gallery models
"""

from datetime import date

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from wagtail.documents.models import Document
from wagtail.rich_text import RichText

from home.models import GalleryIndexPage, GalleryPage, PhotoPage, VideoPage
from home.models.gallery import validate_media_file


class GallerySimpleTests(TestCase):
    """Basic tests for Gallery models."""

    def test_gallery_index_exists(self):
        """Test that GalleryIndexPage model can be instantiated."""
        gallery_index = GalleryIndexPage(
            title="Gallery",
            slug="gallery",
        )
        self.assertEqual(gallery_index.title, "Gallery")

    def test_gallery_index_subpage_types(self):
        """Test that GalleryIndexPage can have GalleryPage as child."""
        # subpage_types is a list of classes, not strings
        self.assertEqual(len(GalleryIndexPage.subpage_types), 1)
        self.assertEqual(GalleryIndexPage.subpage_types[0].__name__, "GalleryPage")

    def test_gallery_page_exists(self):
        """Test that GalleryPage model can be instantiated."""
        gallery = GalleryPage(
            title="Test Gallery",
            slug="test-gallery",
            description=RichText("Test description"),
        )
        self.assertEqual(gallery.title, "Test Gallery")

    def test_gallery_page_subpage_types(self):
        """Test that GalleryPage can have PhotoPage and VideoPage as children."""
        # subpage_types is a list of classes, not strings
        self.assertEqual(len(GalleryPage.subpage_types), 2)
        subpage_type_names = [t.__name__ for t in GalleryPage.subpage_types]
        self.assertIn("PhotoPage", subpage_type_names)
        self.assertIn("VideoPage", subpage_type_names)

    def test_photo_page_exists(self):
        """Test that PhotoPage model can be instantiated."""
        photo = PhotoPage(
            title="Test Photo",
            slug="test-photo",
        )
        self.assertEqual(photo.title, "Test Photo")

    def test_photo_page_has_required_fields(self):
        """Test that PhotoPage has all required fields."""
        photo = PhotoPage()
        self.assertTrue(hasattr(photo, "photo"))
        self.assertTrue(hasattr(photo, "date"))
        self.assertTrue(hasattr(photo, "description"))


class VideoPageValidationTests(TestCase):
    def make_video_page(self, filename, media_type):
        document = Document(
            title=filename,
            file=SimpleUploadedFile(filename, b"test media"),
            collection_id=1,
        )
        return VideoPage(
            title="Test video",
            slug="test-video",
            date=date.today(),
            media_file=document,
            media_type=media_type,
        )

    def test_video_page_rejects_unsupported_file_extensions(self):
        page = self.make_video_page("recording.avi", "video")

        with self.assertRaises(ValidationError) as context:
            page.clean()

        self.assertIn("media_file", context.exception.error_dict)

    def test_video_page_requires_matching_gif_media_type(self):
        page = self.make_video_page("animation.gif", "video")

        with self.assertRaises(ValidationError) as context:
            page.clean()

        self.assertIn("media_type", context.exception.error_dict)

    def test_video_page_requires_video_type_for_non_gif_files(self):
        page = self.make_video_page("recording.mp4", "gif")

        with self.assertRaises(ValidationError) as context:
            page.clean()

        self.assertIn("media_type", context.exception.error_dict)

    def test_legacy_media_validator_rejects_unsupported_extensions(self):
        media_file = SimpleUploadedFile("recording.avi", b"test media")

        with self.assertRaises(ValidationError):
            validate_media_file(media_file)
