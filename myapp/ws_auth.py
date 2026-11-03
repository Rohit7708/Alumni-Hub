"""WebSocket authentication from the normal session cookie.

This replaces Channels' AuthMiddlewareStack, which needs django.contrib.auth
(this project has no Django users: accounts are Firebase accounts). It loads the
Firebase-backed session from the cookie and applies the same checks as
@login_required: signed in, account still valid in Firebase, member role.
"""
from types import SimpleNamespace

from asgiref.sync import sync_to_async
from channels.middleware import BaseMiddleware
from django.conf import settings
from django.http.cookie import parse_cookie
from importlib import import_module

from .auth import MEMBERS, _firebase_account_still_valid


def member_from_session_key(session_key):
    """{uid, role, roll, session_key} for a valid signed-in member session, else None."""
    if not session_key:
        return None
    store = import_module(settings.SESSION_ENGINE).SessionStore(session_key)
    uid = store.get("uid")
    if not uid or store.get("role") not in MEMBERS:
        return None
    if not _firebase_account_still_valid(SimpleNamespace(session=store)):
        return None
    if store.modified:
        store.save()  # keeps the refreshed account-check time
    return {"uid": uid, "role": store.get("role"), "roll": store.get("roll"), "session_key": session_key}


class FirebaseSessionAuthMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        headers = dict(scope.get("headers") or [])
        cookies = parse_cookie(headers.get(b"cookie", b"").decode("latin-1"))
        scope["member"] = await sync_to_async(member_from_session_key, thread_sensitive=False)(
            cookies.get(settings.SESSION_COOKIE_NAME))
        return await super().__call__(scope, receive, send)
