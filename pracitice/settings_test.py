"""Settings for the automated tests: no network, no Redis, no Firebase project needed.

    python manage.py test --settings=pracitice.settings_test
"""
from .settings import *  # noqa: F401,F403

ALUMNIHUB_FAKE_FIREBASE = True   # in-memory Firebase + presence (myapp/testing/fakes.py)
ALUMNIHUB_SEED_DEMO = False      # each test loads the demo data itself

CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
WHITENOISE_USE_FINDERS = True
STORAGES = {"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
