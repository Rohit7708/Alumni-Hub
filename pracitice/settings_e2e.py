"""Settings for the self-contained end-to-end server started by the browser tests (e2e/).

Runs the real app on Daphne against in-memory fakes of Firebase and Redis, preloaded
with demo accounts (myapp/testing/seed.py), so the browser tests need no external services.
"""
import os

from .settings import *  # noqa: F401,F403

ALUMNIHUB_FAKE_FIREBASE = True
ALUMNIHUB_SEED_DEMO = True
DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}  # one server process
CHAT_ALLOWED_ORIGINS = [os.environ.get("E2E_ORIGIN", "http://127.0.0.1:8765")]
WHITENOISE_USE_FINDERS = True
