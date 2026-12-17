#!/bin/bash
# Run all quality checks for the project

set -e  # Exit on error

echo "================================"
echo "Running Ruff Checks..."
echo "================================"
ruff check .
ruff format --check .

echo "================================"
echo "Running Tests..."
echo "================================"
export DJANGO_SETTINGS_MODULE=beobgrp_site.settings.test
coverage run --rcfile=.coveragerc manage.py test home.tests
coverage report --rcfile=.coveragerc

echo ""
echo "================================"
echo "Running Type Checks..."
echo "================================"
ty check --python "$(command -v python)" --exclude 'home/migrations/**' .

echo ""
echo "================================"
echo "✓ All checks passed!"
echo "================================"
