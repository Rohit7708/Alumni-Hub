"""Session-based authorization for AlumniHub.

Firebase checks the password once at sign-in; after that the Django session
(stored server-side) identifies the user. Every view is either marked @public
Every view has explicit public, session, or token-based auth.

No Firebase tokens are kept: at sign-in the ID token is verified with the Admin
SDK and only its auth_time is stored. The periodic re-check asks the Admin SDK
about the account itself, so there is no user credential in the session to leak.
"""
import inspect
import logging
import time
from functools import wraps

from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect
from firebase_admin import exceptions as firebase_exceptions

from .firebase import admin_auth

logger = logging.getLogger(__name__)

STUDENT, ALUMNI, FACULTY = "student", "alumni", "faculty"
MEMBERS = (STUDENT, ALUMNI)
ANY_ROLE = (STUDENT, ALUMNI, FACULTY)

# How often the account is re-checked with Firebase, so accounts that were
# disabled, deleted or had their sessions revoked (e.g. password change) get signed out.
ACCOUNT_RECHECK_SECONDS = 30 * 60


def start_session(request, user, role, roll=None, remember=False):
    """Call after Firebase has verified the password. `user` is pyrebase's sign-in result."""
    # Verify the ID token Firebase just issued; its auth_time is Firebase's own clock
    decoded = admin_auth.verify_id_token(user['idToken'], clock_skew_seconds=10)
    request.session.cycle_key()  # new session id at every sign-in (prevents session fixation)
    request.session['uid'] = decoded['uid']
    request.session['role'] = role
    request.session['roll'] = roll
    request.session['auth_time'] = decoded['auth_time']
    request.session['account_checked_at'] = time.time()
    # Unchecked "Keep me signed in": session ends when the browser closes
    request.session.set_expiry(None if remember else 0)


def _firebase_account_still_valid(request):
    if time.time() - request.session.get('account_checked_at', 0) < ACCOUNT_RECHECK_SECONDS:
        return True
    try:
        account = admin_auth.get_user(request.session['uid'])
    except admin_auth.UserNotFoundError:
        return False  # account deleted
    except (firebase_exceptions.FirebaseError, ValueError) as e:
        # Firebase unreachable or erroring: keep the session and re-check on the next request
        logger.warning("Firebase account re-check failed: %s", e)
        return True
    if account.disabled:
        return False
    # Same rule as Firebase's own revocation check: sessions that started before the
    # account's tokens were revoked (password change, admin revoke) are no longer valid
    revoked_after = (account.tokens_valid_after_timestamp or 0) / 1000
    if request.session.get('auth_time', 0) < revoked_after:
        return False
    request.session['account_checked_at'] = time.time()
    return True


def _deny(api, status):
    if api:
        message = "authentication required" if status == 401 else "forbidden"
        return JsonResponse({"error": message}, status=status)
    if status == 401:
        return redirect("login")
    return HttpResponseForbidden("You do not have access to this page.")


def login_required(roles=ANY_ROLE, api=False):
    """Require a signed-in user with one of `roles`.

    The signed-in user's id comes from the session, never from the URL: a view
    that takes a `session_id` (or `uid`) parameter receives the session's user id.
    If a URL still carries one (old links), it must be the user's own id.
    Use api=True for endpoints called from JavaScript (JSON 401/403 instead of redirects).
    """
    def decorator(view):
        params = inspect.signature(view).parameters
        self_param = next((name for name in ("session_id", "uid") if name in params), None)

        @wraps(view)
        def wrapper(request, *args, **kwargs):
            uid = request.session.get('uid')
            if not uid or not _firebase_account_still_valid(request):
                request.session.flush()
                return _deny(api, 401)
            if request.session.get('role') not in roles:
                return _deny(api, 403)
            owner = kwargs.get('session_id', kwargs.get('uid'))
            if owner is not None and owner != uid:
                return _deny(api, 403)
            if self_param and self_param not in kwargs:
                kwargs[self_param] = uid
            return view(request, *args, **kwargs)
        wrapper.auth_roles = tuple(roles)
        return wrapper
    return decorator


def firebase_token_required(view):
    """Authenticate server-to-server JSON requests with a Firebase ID token."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return JsonResponse({"error": "authentication required"}, status=401)

        try:
            decoded = admin_auth.verify_id_token(token, check_revoked=True)
        except (ValueError, firebase_exceptions.FirebaseError):
            return JsonResponse({"error": "authentication required"}, status=401)

        uid = decoded.get("uid")
        if not uid:
            return JsonResponse({"error": "authentication required"}, status=401)

        from .firebase import database

        details = database.child("users").child(uid).child("details").get().val() or {}
        role = details.get("role")
        if role not in ANY_ROLE:
            faculty = database.child("faculty").child(uid).child("details").get().val() or {}
            role = FACULTY if faculty.get("role") == FACULTY else None
        if role not in ANY_ROLE:
            return JsonResponse({"error": "forbidden"}, status=403)

        request.firebase_uid = uid
        request.firebase_role = role
        return view(request, *args, **kwargs)

    wrapper.auth_roles = ("firebase_token",)
    return wrapper


def public(view):
    """Mark a view as intentionally reachable without signing in."""
    view.auth_roles = ("public",)
    return view


def is_own_roll(request, roll):
    return bool(roll) and roll == request.session.get('roll')
