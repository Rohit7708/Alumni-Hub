"""One-off copy of the old SQLite data (db.sqlite3 + media/) into Firebase.

    python manage.py migrate_sqlite_to_firebase [--sqlite path] [--delete-local]

Safe to run more than once: migrated rows get fixed keys, so a re-run overwrites
instead of duplicating. Files are uploaded only when the Storage bucket exists;
run it again after enabling Storage to upload them.

--delete-local removes media/ and db.sqlite3 afterwards, but only if the bucket
exists and every local file was confirmed to be in Firebase Storage.
"""
import datetime
import mimetypes
import os
import shutil
import sqlite3

from django.conf import settings
from django.core.management.base import BaseCommand
from firebase_admin import db, storage

import myapp.firebase  # noqa: F401  initializes the Firebase Admin SDK


def _migrated_key(row_id):
    # Sorts before Firebase push keys, so migrated rows stay "oldest first"
    return f"-000migrated{row_id:08d}"


class Command(BaseCommand):
    help = "Copy quiz data, profile photos and attachments from SQLite into Firebase"

    def add_arguments(self, parser):
        parser.add_argument("--sqlite", default=os.path.join(settings.BASE_DIR, "db.sqlite3"))
        parser.add_argument("--media", default=os.path.join(settings.BASE_DIR, "media"))
        parser.add_argument("--delete-local", action="store_true",
                            help="Delete media/ and the SQLite file once everything is confirmed in Firebase")

    def handle(self, *args, **options):
        self.media_root = options["media"]
        self.uploaded = set()
        con = sqlite3.connect(options["sqlite"])
        con.row_factory = sqlite3.Row
        q = lambda sql: con.execute(sql).fetchall()

        bucket = storage.bucket()
        self.files_enabled = bucket.exists()
        if not self.files_enabled:
            self.stdout.write(self.style.WARNING(
                f"Storage bucket {bucket.name} does not exist yet: copying records only. "
                "Enable Storage in the Firebase console and run this again to upload files."))
        self.bucket = bucket

        categories = q("select id, title, detail, image from myapp_category")
        for c in categories:
            image = self._upload("category_images", c["image"])
            db.reference(f"quiz/categories/c{c['id']}").set({
                "id": c["id"], "title": c["title"], "detail": c["detail"],
                "image_path": image.get("path"), "image_name": image.get("name")})

        questions = q("select id, category_id, question, opt_1, opt_2, opt_3, opt_4, right_opt from myapp_quizquestion")
        for r in questions:
            db.reference(f"quiz/questions/c{r['category_id']}/q{r['id']}").set(dict(r))

        # New ids continue after the migrated ones
        db.reference("quiz/counters").update({
            "category": max([c["id"] for c in categories], default=0),
            "question": max([r["id"] for r in questions], default=0)})

        answers = q("select id, user, category_id, question_id, right_answer from myapp_usersubmittedanswer")
        for r in answers:
            db.reference(f"quiz/answers/{r['user']}/c{r['category_id']}/{_migrated_key(r['id'])}").set(
                {"question_id": r["question_id"], "right_answer": r["right_answer"]})

        # Quizzes finished before migration: record them as completed (their creds were already
        # awarded by the old code) so they are not awarded a second time
        totals = {c: n for c, n in q("select category_id, count(*) from myapp_quizquestion group by category_id")}
        for r in q("select a.user, a.category_id, count(*) n, sum(a.right_answer = qq.right_opt) score "
                   "from myapp_usersubmittedanswer a join myapp_quizquestion qq on qq.id = a.question_id "
                   "group by a.user, a.category_id"):
            if r["n"] >= totals.get(r["category_id"], 0) > 0:
                db.reference(f"quiz/completed/{r['user']}/c{r['category_id']}").set(
                    {"score": r["score"] or 0, "at": "migrated"})

        attempts = q("select id, user, category_id, attemt_time from myapp_usercategoryattempts")
        for r in attempts:
            when = datetime.datetime.fromisoformat(r["attemt_time"]).replace(tzinfo=datetime.timezone.utc)
            db.reference(f"quiz/attempts/c{r['category_id']}/{r['user']}/{_migrated_key(r['id'])}").set(
                {"time": when.isoformat()})

        images = q("select user_id, image from myapp_userimage")
        for r in images:
            if self.files_enabled:
                db.reference(f"user_images/{r['user_id']}").set(self._upload("user_images", r["image"]))

        files = q("select not_id, attachment from myapp_notification_upload")
        for r in files:
            if self.files_enabled:
                db.reference(f"notification_files/{r['not_id']}").set(self._upload("files", r["attachment"]))

        self.stdout.write(self.style.SUCCESS(
            f"Copied {len(categories)} categories, {len(questions)} questions, {len(answers)} answers, "
            f"{len(attempts)} attempts; profile photos: {len(images) if self.files_enabled else 'skipped'}, "
            f"attachments: {len(files) if self.files_enabled else 'skipped'}"))

        if self.files_enabled:
            # Files on disk that no database row points to (older uploads) are kept in Firebase too
            for folder, _, names in os.walk(self.media_root):
                for name in names:
                    rel = os.path.relpath(os.path.join(folder, name), self.media_root)
                    if rel not in self.uploaded:
                        self._upload(os.path.dirname(rel) or "unsorted", rel)

        con.close()
        if options["delete_local"]:
            self._delete_local(options["sqlite"])

    def _delete_local(self, sqlite_path):
        if not self.files_enabled:
            self.stdout.write(self.style.ERROR("Not deleting anything: the Storage bucket does not exist yet."))
            return
        missing = []
        for folder, _, names in os.walk(self.media_root):
            for name in names:
                rel = os.path.relpath(os.path.join(folder, name), self.media_root)
                blob_path = f"{os.path.dirname(rel) or 'unsorted'}/migrated/{name}"
                blob = self.bucket.get_blob(blob_path)
                if blob is None or blob.size != os.path.getsize(os.path.join(folder, name)):
                    missing.append(rel)
        if missing:
            self.stdout.write(self.style.ERROR(f"Not deleting anything: {len(missing)} file(s) not confirmed in Storage: {missing[:5]}"))
            return
        shutil.rmtree(self.media_root, ignore_errors=True)
        if os.path.exists(sqlite_path):
            os.remove(sqlite_path)
        self.stdout.write(self.style.SUCCESS("All files confirmed in Firebase Storage; deleted media/ and the SQLite file."))

    def _upload(self, folder, relative_path):
        """Upload media/<relative_path> to <folder>/migrated/<name>; returns {path, name} or {}."""
        local = os.path.join(self.media_root, relative_path or "")
        if not (self.files_enabled and relative_path and os.path.isfile(local)):
            return {}
        name = os.path.basename(relative_path)
        path = f"{folder}/migrated/{name}"
        self.bucket.blob(path).upload_from_filename(local, content_type=mimetypes.guess_type(name)[0])
        self.uploaded.add(relative_path)
        return {"path": path, "name": name}
