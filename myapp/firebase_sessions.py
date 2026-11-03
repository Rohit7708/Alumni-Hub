"""Django session backend that stores sessions in the Firebase Realtime Database.

    sessions/<session key>   {data, expire}

`data` is Django's signed session encoding; `expire` is a Unix timestamp. Only the
server (Admin SDK) can reach this path: the database rules deny all client access.
Expired sessions are ignored on load; `python manage.py clear_firebase_sessions`
deletes them.
"""
import time

from django.contrib.sessions.backends.base import CreateError, SessionBase
from firebase_admin import db

from . import firebase  # noqa: F401  initializes the Firebase Admin SDK


def _ref(session_key):
    return db.reference(f"sessions/{session_key}")


class SessionStore(SessionBase):
    def load(self):
        rec = _ref(self.session_key).get() if self._valid_session_key(self.session_key) else None
        if not rec or rec.get("expire", 0) < time.time():
            self._session_key = None
            return {}
        return self.decode(rec.get("data", ""))

    def exists(self, session_key):
        return self._valid_session_key(session_key) and _ref(session_key).get(shallow=True) is not None

    def create(self):
        while True:
            self._session_key = self._get_new_session_key()
            try:
                self.save(must_create=True)
            except CreateError:
                continue
            self.modified = True
            return

    def save(self, must_create=False):
        if self.session_key is None:
            return self.create()
        rec = {"data": self.encode(self._get_session(no_load=must_create)),
               "expire": time.time() + self.get_expiry_age()}
        ref = _ref(self._get_or_create_session_key())
        if must_create:
            # Only write if the key is unused; otherwise leave the existing session alone
            stored = ref.transaction(lambda current: rec if current is None else current)
            if stored != rec:
                raise CreateError
        else:
            ref.set(rec)

    def delete(self, session_key=None):
        session_key = session_key or self.session_key
        if self._valid_session_key(session_key):
            _ref(session_key).delete()

    @classmethod
    def clear_expired(cls):
        now = time.time()
        for key, rec in (db.reference("sessions").get() or {}).items():
            if (rec or {}).get("expire", 0) < now:
                _ref(key).delete()

    def _valid_session_key(self, key):
        return bool(key) and len(key) >= 8 and key.isalnum()
