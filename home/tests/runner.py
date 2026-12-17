import tempfile
from pathlib import Path

from django.conf import settings
from django.test.runner import DiscoverRunner
from django.test.utils import override_settings


class IsolatedMediaDiscoverRunner(DiscoverRunner):
    def run_tests(self, test_labels, **kwargs):
        with tempfile.TemporaryDirectory(prefix="beobgrp-test-files-") as test_root:
            media_root = Path(test_root, "media")
            compress_root = Path(test_root, "compress")
            media_root.mkdir()
            compress_root.mkdir()
            staticfiles_dirs = [*settings.STATICFILES_DIRS, str(compress_root)]
            with override_settings(
                MEDIA_ROOT=str(media_root),
                COMPRESS_ROOT=str(compress_root),
                STATICFILES_DIRS=staticfiles_dirs,
            ):
                return super().run_tests(test_labels, **kwargs)
