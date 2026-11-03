"""
ASGI config for pracitice project: serves normal HTTP pages and the chat WebSocket.

Run with: daphne -b 0.0.0.0 -p 8000 pracitice.asgi:application
(`python manage.py runserver` uses Daphne automatically in development.)
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pracitice.settings')

# Initialize Django before importing anything that uses settings or the app
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import OriginValidator  # noqa: E402
from django.conf import settings  # noqa: E402

from myapp.routing import websocket_urlpatterns  # noqa: E402
from myapp.ws_auth import FirebaseSessionAuthMiddleware  # noqa: E402

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    # Only pages served from our own origins may open the chat socket (blocks cross-site WebSocket hijacking)
    "websocket": OriginValidator(
        FirebaseSessionAuthMiddleware(URLRouter(websocket_urlpatterns)),
        settings.CHAT_ALLOWED_ORIGINS,
    ),
})
