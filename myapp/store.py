"""Firebase-backed storage for everything that used to live in SQLite.

Records go in the Realtime Database, uploaded files in Cloud Storage for Firebase.
The objects returned keep the attribute names templates used with the old Django
models (img.image.url, attachment.attachment.url, row.question.right_opt, ...),
so templates did not have to change.

Database layout:
    user_images/<uid>                        {path, name}
    notification_files/<notification id>     {path, name}
    quiz/counters/{category,question}        last id handed out
    quiz/categories/c<id>                    {id, title, detail, image_path, image_name}
    quiz/questions/c<category>/q<id>         {id, category_id, question, opt_1..opt_4, right_opt}
    quiz/answers/<user>/c<category>/<push>   {question_id, right_answer}
    quiz/completed/<user>/c<category>        {score, at}   (written once, creds awarded once)
    quiz/attempts/c<category>/<user>/<push>  {time}
"""
import datetime
import os
import re
import uuid
from functools import cached_property
from types import SimpleNamespace

from django.http import Http404
from firebase_admin import db, storage

from . import firebase  # noqa: F401  initializes the Firebase Admin SDK

# Files are only reachable through signed links that expire, never public URLs
SIGNED_URL_LIFETIME = datetime.timedelta(hours=1)

_SAFE_KEY = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _key(value):
    """Return value as a database key, or None if it could escape its path."""
    value = str(value)
    return value if _SAFE_KEY.match(value) else None


def _int_id(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise Http404("Not found")


# ---------- Files ----------

class StoredFile:
    def __init__(self, path, name):
        self.path = path
        self.name = name or ""

    @cached_property
    def url(self):
        if not self.path:
            return ""
        try:
            return storage.bucket().blob(self.path).generate_signed_url(SIGNED_URL_LIFETIME, version="v4")
        except Exception:
            return ""

    def __str__(self):
        return self.name

    def __bool__(self):
        return bool(self.path)


IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
DOCUMENT_TYPES = IMAGE_TYPES | {"application/pdf", "application/msword",
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def validate_upload(uploaded, allowed_types, max_mb):
    """Return an error message, or None if the upload is acceptable."""
    if uploaded.content_type not in allowed_types:
        return "That file type isn't allowed."
    if uploaded.size > max_mb * 1024 * 1024:
        return f"Files must be {max_mb} MB or smaller."
    return None


def upload_file(folder, uploaded):
    name = os.path.basename(uploaded.name)
    path = f"{folder}/{uuid.uuid4().hex}/{name}"
    storage.bucket().blob(path).upload_from_file(uploaded, content_type=uploaded.content_type, rewind=True)
    return {"path": path, "name": name}


def _delete_file(path):
    if path:
        try:
            storage.bucket().blob(path).delete()
        except Exception:
            pass


# ---------- Profile photos ----------

def get_user_image(uid):
    uid = _key(uid)
    rec = db.reference(f"user_images/{uid}").get() if uid else None
    if not rec:
        return None
    return SimpleNamespace(user_id=uid, image=StoredFile(rec.get("path"), rec.get("name")))


def set_user_image(uid, uploaded):
    uid = _key(uid)
    if not uid:
        return
    ref = db.reference(f"user_images/{uid}")
    old = ref.get()
    ref.set(upload_file("user_images", uploaded))
    if old:
        _delete_file(old.get("path"))


# ---------- Notification / job attachments ----------

def get_attachment(not_id):
    not_id = _key(not_id)
    rec = db.reference(f"notification_files/{not_id}").get() if not_id else None
    if not rec:
        return None
    return SimpleNamespace(not_id=not_id, attachment=StoredFile(rec.get("path"), rec.get("name")))


def add_attachment(not_id, uploaded):
    not_id = _key(not_id)
    if not_id:
        db.reference(f"notification_files/{not_id}").set(upload_file("files", uploaded))


# ---------- Quiz ----------

class Category(SimpleNamespace):
    def __str__(self):
        return self.title or ""


class Question(SimpleNamespace):
    def __str__(self):
        return self.question or ""


def _next_id(name):
    return db.reference(f"quiz/counters/{name}").transaction(lambda current: (current or 0) + 1)


def _category(rec):
    return Category(id=rec["id"], title=rec.get("title"), detail=rec.get("detail"),
                    image=StoredFile(rec.get("image_path"), rec.get("image_name")))


def categories():
    recs = db.reference("quiz/categories").get() or {}
    return [_category(r) for r in sorted(recs.values(), key=lambda r: r["id"])]


def get_category(category_id):
    rec = db.reference(f"quiz/categories/c{_int_id(category_id)}").get()
    if not rec:
        raise Http404("Category not found")
    return _category(rec)


def create_category(title, detail, uploaded_image):
    category_id = _next_id("category")
    image = upload_file("category_images", uploaded_image) if uploaded_image else {}
    rec = {"id": category_id, "title": title, "detail": detail,
           "image_path": image.get("path"), "image_name": image.get("name")}
    db.reference(f"quiz/categories/c{category_id}").set(rec)
    return _category(rec)


def questions(category_id):
    recs = db.reference(f"quiz/questions/c{_int_id(category_id)}").get() or {}
    return [Question(**r) for r in sorted(recs.values(), key=lambda r: r["id"])]


def get_question(category_id, question_id):
    rec = db.reference(f"quiz/questions/c{_int_id(category_id)}/q{_int_id(question_id)}").get()
    if not rec:
        raise Http404("Question not found")
    return Question(**rec)


def next_question(category_id, after_id=None):
    """First question of the category, or the first one after `after_id`."""
    after = _int_id(after_id) if after_id is not None else None
    for q in questions(category_id):
        if after is None or q.id > after:
            return q
    return None


def create_question(category_id, **fields):
    question_id = _next_id("question")
    rec = {"id": question_id, "category_id": _int_id(category_id), **fields}
    db.reference(f"quiz/questions/c{rec['category_id']}/q{question_id}").set(rec)
    return Question(**rec)


def add_answer(user, category_id, question_id, answer):
    """Record an answer once; returns False if this question was already answered."""
    user = _key(user)
    if not user:
        return False
    question_id = _int_id(question_id)
    ref = db.reference(f"quiz/answers/{user}/c{_int_id(category_id)}")
    if any((a or {}).get("question_id") == question_id for a in (ref.get() or {}).values()):
        return False
    ref.push({"question_id": question_id, "right_answer": answer})
    return True


def answered_question_ids(user, category_id):
    user = _key(user)
    recs = db.reference(f"quiz/answers/{user}/c{_int_id(category_id)}").get() if user else None
    return {(a or {}).get("question_id") for a in (recs or {}).values()}


def mark_quiz_completed(user, category_id, score):
    """Atomically mark a quiz finished; True only the first time (so creds are awarded once)."""
    user = _key(user)
    if not user:
        return False
    ref = db.reference(f"quiz/completed/{user}/c{_int_id(category_id)}")
    record = {"score": score, "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    stored = ref.transaction(lambda current: record if current is None else current)
    return stored == record


def completed_quizzes(user):
    user = _key(user)
    recs = db.reference(f"quiz/completed/{user}").get() if user else None
    return {int(k[1:]): v for k, v in (recs or {}).items() if k.startswith("c")}


def answers(user, category_id):
    """A user's answers in a category, oldest first, each with its .question."""
    user = _key(user)
    recs = db.reference(f"quiz/answers/{user}/c{_int_id(category_id)}").get() if user else None
    by_id = {q.id: q for q in questions(category_id)}
    rows = []
    for key in sorted(recs or {}):
        rec = recs[key]
        rows.append(SimpleNamespace(user=user, right_answer=rec.get("right_answer"),
                                    question=by_id.get(rec.get("question_id"), Question(question="", right_opt=None))))
    return rows


def add_attempt(user, category_id):
    user = _key(user)
    if user:
        db.reference(f"quiz/attempts/c{_int_id(category_id)}/{user}").push(
            {"time": datetime.datetime.now(datetime.timezone.utc).isoformat()})


def attempts(user, category_id):
    user = _key(user)
    recs = db.reference(f"quiz/attempts/c{_int_id(category_id)}/{user}").get() if user else None
    return [SimpleNamespace(user=user, attemt_time=datetime.datetime.fromisoformat(recs[k]["time"]))
            for k in sorted(recs or {})]


def attempt_users(category_id):
    return list((db.reference(f"quiz/attempts/c{_int_id(category_id)}").get(shallow=True) or {}).keys())
