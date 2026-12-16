#!/bin/bash
# Run all quality checks for the project

set -e  # Exit on error

echo "================================"
echo "Running Tests..."
echo "================================"
export DJANGO_SETTINGS_MODULE=beobgrp_site.settings.test
python manage.py test home.tests

echo ""
echo "================================"
echo "Running Type Checks..."
echo "================================"
ty check --python "$(command -v python)" --exclude 'home/migrations/**' .

echo ""
echo "================================"
echo "✓ All checks passed!"
echo "================================"
