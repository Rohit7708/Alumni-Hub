"""Give conversations with an old `dm_<uidA>_<uidB>` id (which exposed both user ids
in URLs) a random id. Messages, read state and inbox entries move with them.

    python manage.py migrate_conversation_ids

Safe to run more than once: only `dm_` conversations are touched.
"""
from django.core.management.base import BaseCommand
from firebase_admin import db

from myapp import chat_store


class Command(BaseCommand):
    help = "Replace old dm_<uid>_<uid> conversation ids with random ids"

    def handle(self, *args, **options):
        moved = 0
        for old_id, record in (db.reference("conversations").get() or {}).items():
            if not old_id.startswith("dm_") or not record:
                continue
            members = list((record.get("members") or {}).keys())
            pair = "_".join(sorted(members))
            new_id = db.reference(f"direct_conversations/{pair}").get()
            if not (new_id and str(new_id).startswith("c_")):
                new_id = chat_store.new_conversation_id()
            updates = {
                f"conversations/{new_id}": record,
                f"messages/{new_id}": db.reference(f"messages/{old_id}").get(),
                f"direct_conversations/{pair}": new_id,
                f"conversations/{old_id}": None,
                f"messages/{old_id}": None,
            }
            for uid in members:
                entry = db.reference(f"user_conversations/{uid}/{old_id}").get()
                if entry:
                    updates[f"user_conversations/{uid}/{new_id}"] = entry
                updates[f"user_conversations/{uid}/{old_id}"] = None
            db.reference().update(updates)
            moved += 1
        self.stdout.write(self.style.SUCCESS(f"Gave {moved} conversation(s) a random id."))
