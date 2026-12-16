"""Settings for tests using an isolated PostgreSQL database."""

from secrets import token_hex

from .base import *

_test_database_name = f"beobgrp_test_{token_hex(16)}"
SECRET_KEY = "test-only-secret-key-not-used-outside-tests"
DATABASES = {
    "default": {
        **DATABASES["default"],
        "NAME": _test_database_name,
        "TEST": {"NAME": _test_database_name},
    }
}
TEST_RUNNER = "home.tests.runner.IsolatedMediaDiscoverRunner"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

# Disable debug during tests
DEBUG = False

# Speed up password hashing during tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Compile the site's SCSS so browser tests exercise the real responsive styles.
COMPRESS_ENABLED = True
COMPRESS_OFFLINE = False

# Use simple media storage for tests
DEFAULT_FILE_STORAGE = "django.core.files.storage.FileSystemStorage"

# Disable dbbackup during tests
DBBACKUP_STORAGE = "django.core.files.storage.FileSystemStorage"
DBBACKUP_STORAGE_OPTIONS = {"location": "/tmp/"}
