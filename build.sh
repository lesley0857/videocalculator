#!/usr/bin/env bash
set -e

python -m pip install -r requirements/production.txt

# Keep build-time Django commands on the same production settings as the
# Render runtime, regardless of the environment provided by the build image.
export DJANGO_SETTINGS_MODULE=videocalculatorproject.settings.production

python manage.py collectstatic --noinput
python manage.py verify_static_manifest
python manage.py migrate --noinput
python manage.py seed_initial_data --noinput
