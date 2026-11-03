"""In-memory stand-ins for Firebase (Realtime Database, Storage, Auth) and the
Redis-backed chat presence helpers.

They replace the services *underneath* the app, so tests run the real views,
session backend, decorators, chat consumer and data code, just without network.
Call install() once at startup; reset() between tests.
"""
import copy
import random
import string
import threading
import time
from collections import OrderedDict
from types import SimpleNamespace


# ---------- Realtime Database ----------

def _parts(path):
    return [p for p in str(path or "").strip("/").split("/") if p]


def _prune(value):
    """Firebase drops nulls and empty objects."""
    if isinstance(value, dict):
        cleaned = {str(k): _prune(v) for k, v in value.items()}
        cleaned = {k: v for k, v in cleaned.items() if v is not None}
        return cleaned or None
    return value


class FakeDatabase:
    def __init__(self):
        self.root = {}
        self.lock = threading.RLock()

    def reset(self):
        with self.lock:
            self.root = {}

    def get(self, path):
        with self.lock:
            node = self.root
            for p in _parts(path):
                if not isinstance(node, dict) or p not in node:
                    return None
                node = node[p]
            return copy.deepcopy(node)

    def set(self, path, value):
        with self.lock:
            value = _prune(copy.deepcopy(value))
            parts = _parts(path)
            if not parts:
                self.root = value or {}
                return
            if value is None:
                return self.delete(path)
            node = self.root
            for p in parts[:-1]:
                if not isinstance(node.get(p), dict):
                    node[p] = {}
                node = node[p]
            node[parts[-1]] = value

    def delete(self, path):
        with self.lock:
            parts = _parts(path)
            if not parts:
                self.root = {}
                return
            trail, node = [], self.root
            for p in parts[:-1]:
                if not isinstance(node, dict) or p not in node:
                    return
                trail.append((node, p))
                node = node[p]
            if isinstance(node, dict):
                node.pop(parts[-1], None)
            for parent, key in reversed(trail):  # remove parents left empty
                if parent[key] == {}:
                    parent.pop(key)

    def reference(self, path="/", app=None, url=None):
        return FakeReference(self, "/".join(_parts(path)))


def _push_id():
    from myapp.chat_store import push_id
    return push_id()


class FakeReference:
    def __init__(self, db, path):
        self._db, self.path = db, path

    @property
    def key(self):
        return _parts(self.path)[-1] if self.path else None

    def child(self, path):
        return FakeReference(self._db, "/".join(_parts(self.path) + _parts(path)))

    def get(self, etag=False, shallow=False):
        value = self._db.get(self.path)
        if shallow and isinstance(value, dict):
            return {k: True for k in value}
        return value

    def set(self, value):
        self._db.set(self.path, value)

    def update(self, value):
        with self._db.lock:
            for k, v in value.items():
                self._db.set("/".join(_parts(self.path) + _parts(k)), v)

    def push(self, value=""):
        ref = self.child(_push_id())
        if value != "":
            ref.set(value)
        return ref

    def delete(self):
        self._db.delete(self.path)

    def transaction(self, fn):
        with self._db.lock:
            new = fn(self._db.get(self.path))
            self._db.set(self.path, new)
            return copy.deepcopy(new)

    def order_by_key(self):
        return FakeQuery(self, None)

    def order_by_child(self, child):
        return FakeQuery(self, child)


class FakeQuery:
    def __init__(self, ref, child):
        self.ref, self.child = ref, child
        self.start = self.end = None
        self.first = self.last = None

    def start_at(self, v):
        self.start = v
        return self

    def end_at(self, v):
        self.end = v
        return self

    def limit_to_first(self, n):
        self.first = n
        return self

    def limit_to_last(self, n):
        self.last = n
        return self

    def get(self):
        data = self.ref.get() or {}
        sort_key = (lambda kv: kv[0]) if self.child is None else (lambda kv: ((kv[1] or {}).get(self.child), kv[0]))
        rows = sorted(data.items(), key=sort_key)
        value = (lambda kv: kv[0]) if self.child is None else (lambda kv: (kv[1] or {}).get(self.child))
        if self.start is not None:
            rows = [r for r in rows if value(r) is not None and value(r) >= self.start]
        if self.end is not None:
            rows = [r for r in rows if value(r) is not None and value(r) <= self.end]
        if self.first is not None:
            rows = rows[:self.first]
        if self.last is not None:
            rows = rows[-self.last:]
        return OrderedDict(rows)


# ---------- Storage ----------

class FakeBlob:
    def __init__(self, bucket, path):
        self.bucket, self.name = bucket, path

    @property
    def size(self):
        return len(self.bucket.files.get(self.name, b""))

    def upload_from_file(self, f, content_type=None, rewind=False):
        if rewind:
            f.seek(0)
        self.bucket.files[self.name] = f.read()

    def upload_from_filename(self, filename, content_type=None):
        with open(filename, "rb") as f:
            self.bucket.files[self.name] = f.read()

    def generate_signed_url(self, expiration=None, version=None, **kwargs):
        return f"/__fake_storage__/{self.name}"

    def delete(self):
        self.bucket.files.pop(self.name, None)

    def exists(self):
        return self.name in self.bucket.files


class FakeBucket:
    name = "fake-bucket.firebasestorage.app"

    def __init__(self):
        self.files = {}

    def blob(self, path):
        return FakeBlob(self, path)

    def get_blob(self, path):
        return FakeBlob(self, path) if path in self.files else None

    def exists(self):
        return True


# ---------- Auth (email/password sign-in + Admin SDK checks) ----------

class FakeAuthError(Exception):
    """Mimics pyrebase raising requests.HTTPError with the Firebase error code in the text."""


class FakeAuth:
    def __init__(self):
        self.accounts = {}      # email -> {uid, password, disabled, tokens_valid_after}
        self.reset_emails = []

    def reset(self):
        self.accounts, self.reset_emails = {}, []

    def _uid(self):
        return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(28))

    def add_account(self, email, password, uid=None):
        uid = uid or self._uid()
        self.accounts[email.lower()] = {"uid": uid, "password": password, "disabled": False, "tokens_valid_after": 0}
        return uid

    # pyrebase-style
    def sign_in_with_email_and_password(self, email, password):
        acct = self.accounts.get((email or "").lower())
        if not acct or acct["password"] != password:
            raise FakeAuthError('{"error": {"message": "INVALID_LOGIN_CREDENTIALS"}}')
        if acct["disabled"]:
            raise FakeAuthError('{"error": {"message": "USER_DISABLED"}}')
        uid = acct["uid"]
        return {"localId": uid, "email": email, "idToken": f"fake-id:{uid}", "refreshToken": f"fake-refresh:{uid}"}

    def create_user_with_email_and_password(self, email, password):
        if not email or "@" not in email:
            raise FakeAuthError('{"error": {"message": "INVALID_EMAIL"}}')
        if (email or "").lower() in self.accounts:
            raise FakeAuthError('{"error": {"message": "EMAIL_EXISTS"}}')
        if len(password or "") < 6:
            raise FakeAuthError('{"error": {"message": "WEAK_PASSWORD"}}')
        uid = self.add_account(email, password)
        return {"localId": uid, "email": email, "idToken": f"fake-id:{uid}", "refreshToken": f"fake-refresh:{uid}"}

    def send_password_reset_email(self, email):
        self.reset_emails.append(email)
        return {"email": email}

    # Admin SDK-style
    def verify_id_token(self, token, check_revoked=False, app=None, clock_skew_seconds=0):
        if not str(token).startswith("fake-id:"):
            raise ValueError("invalid token")
        return {"uid": token.split(":", 1)[1], "auth_time": int(time.time())}

    def get_user(self, uid, app=None):
        from firebase_admin import auth as admin_auth
        for acct in self.accounts.values():
            if acct["uid"] == uid:
                return SimpleNamespace(uid=uid, disabled=acct["disabled"],
                                       tokens_valid_after_timestamp=acct["tokens_valid_after"])
        raise admin_auth.UserNotFoundError("No user record found")


# ---------- Chat presence / rate limit / dedupe (instead of Redis) ----------

class FakePresence:
    def __init__(self):
        self.reset()

    def reset(self):
        self.tabs, self.rates, self.client_ids = {}, {}, set()

    async def tab_connected(self, uid, channel):
        was = bool(self.tabs.get(uid))
        self.tabs.setdefault(uid, set()).add(channel)
        return not was

    async def heartbeat(self, uid, channel):
        self.tabs.setdefault(uid, set()).add(channel)

    async def tab_disconnected(self, uid, channel):
        self.tabs.get(uid, set()).discard(channel)
        return not self.tabs.get(uid)

    def is_online(self, uid):
        return bool(self.tabs.get(uid))

    async def allow_message(self, uid):
        from myapp import presence
        window = (uid, int(time.time() // presence.RATE_WINDOW))
        self.rates[window] = self.rates.get(window, 0) + 1
        return self.rates[window] <= presence.RATE_LIMIT

    async def claim_client_id(self, uid, client_id):
        if not client_id:
            return True
        key = (uid, client_id)
        if key in self.client_ids:
            return False
        self.client_ids.add(key)
        return True


# ---------- wiring ----------

DB = FakeDatabase()
BUCKET = FakeBucket()
AUTH = FakeAuth()
PRESENCE = FakePresence()
_installed = False


def install():
    """Point the Firebase SDKs and the presence helpers at the in-memory fakes."""
    global _installed
    if _installed:
        return
    import firebase_admin.auth
    import firebase_admin.db
    import firebase_admin.storage
    firebase_admin.db.reference = DB.reference
    firebase_admin.storage.bucket = lambda name=None, app=None: BUCKET
    firebase_admin.auth.verify_id_token = AUTH.verify_id_token
    firebase_admin.auth.get_user = AUTH.get_user

    from myapp import firebase, presence
    firebase.authe = AUTH  # password sign-in / sign-up / reset (pyrebase in production)
    for name in ("tab_connected", "heartbeat", "tab_disconnected", "is_online", "allow_message", "claim_client_id"):
        setattr(presence, name, getattr(PRESENCE, name))
    _installed = True


def reset():
    DB.reset()
    BUCKET.files.clear()
    AUTH.reset()
    PRESENCE.reset()
