#!/usr/bin/env bash
# Render build step: install packages and collect static files (served by WhiteNoise).
# No database migrations: all data lives in Firebase.
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
