import json
import os
import firebase_admin
import pyrebase
from django.conf import settings
from firebase_admin import auth as admin_auth, credentials, db as admin_db

SERVICE_ACCOUNT = os.path.join(settings.BASE_DIR, "firebase-service-account.json")

config = {
    'apiKey': "AIzaSyB0IHawMvIyE8tSW_AhbcyR5OFdgLwNAAQ",
    'authDomain': "alumnihub-b9651.firebaseapp.com",
    'databaseURL': "https://alumnihub-b9651-default-rtdb.firebaseio.com",
    'projectId': "alumnihub-b9651",
    'storageBucket': "alumnihub-b9651.firebasestorage.app",
    'messagingSenderId': "1075986892395",
    'appId': "1:1075986892395:web:730c5f39603317f6d2d32e",
    'measurementId': "G-VH5C6SH1MF",
}

# Admin SDK: database access, token verification and account checks, all server-side
# In test/e2e settings the in-memory fakes (myapp/testing/fakes.py) replace Firebase entirely
def _service_account():
    """The Admin SDK key: from the FIREBASE_SERVICE_ACCOUNT_JSON secret in production, else the local file."""
    raw = os.environ.get('FIREBASE_SERVICE_ACCOUNT_JSON')
    if raw:
        return credentials.Certificate(json.loads(raw))
    return credentials.Certificate(os.environ.get('FIREBASE_SERVICE_ACCOUNT_FILE', SERVICE_ACCOUNT))


if not getattr(settings, 'ALUMNIHUB_FAKE_FIREBASE', False) and not firebase_admin._apps:
    firebase_admin.initialize_app(_service_account(), {
        'databaseURL': config['databaseURL'],
        'storageBucket': config['storageBucket'],
    })

# pyrebase is only used for email/password sign-in, sign-up and password reset (Firebase Auth REST API).
# It gets no service account, so it never touches the deprecated oauth2client signing code.
firebase=pyrebase.initialize_app(config)
authe = firebase.auth()


class _Snapshot:
    def __init__(self, value):
        self._value = value

    def val(self):
        return self._value


class _Node:
    """pyrebase-style `database.child(...).get().val() / .set() / .update()` on top of the Admin SDK."""

    def __init__(self, path=""):
        self._path = path

    def child(self, *parts):
        return _Node("/".join([self._path, *[str(p).strip("/") for p in parts]]).strip("/"))

    def _ref(self):
        return admin_db.reference(self._path or "/")

    def get(self, *_ignored):
        return _Snapshot(self._ref().get())

    def set(self, data):
        self._ref().set(data)
        return data

    def update(self, data):
        self._ref().update(data)
        return data

    def push(self, data):
        return {"name": self._ref().push(data).key}

    def remove(self):
        self._ref().delete()


database = _Node()
