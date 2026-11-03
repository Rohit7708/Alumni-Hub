"""Move messages from the old flat `Messages` node (keyed by roll number) into
conversations (keyed by Firebase uid).

    python manage.py migrate_chat_to_conversations

Safe to run more than once: each old message always maps to the same new id.
The old `Messages` node is left untouched.
"""
import datetime
import random

from django.core.management.base import BaseCommand
from firebase_admin import db

from myapp import chat_store

OLD_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"  # server local time, as the old chat stored it


class Command(BaseCommand):
    help = "Migrate old chat messages into the conversation-based chat"

    def handle(self, *args, **options):
        users = db.reference("users").get() or {}
        uid_by_roll = {(rec or {}).get("details", {}).get("roll"): uid for uid, rec in users.items()}
        uid_by_roll.pop(None, None)
        reads = db.reference("chat_reads").get() or {}

        moved, skipped, per_conversation = 0, 0, {}
        for old_key, rec in (db.reference("Messages").get() or {}).items():
            m = (rec or {}).get("details") or {}
            sender, receiver = uid_by_roll.get(m.get("sender")), uid_by_roll.get(m.get("receiver"))
            text = (m.get("message") or "").strip()[:chat_store.MAX_MESSAGE_LENGTH]
            if not (sender and receiver and sender != receiver and text):
                skipped += 1
                continue
            try:
                when = datetime.datetime.strptime(m.get("timestamp", ""), OLD_TIME_FORMAT)
            except ValueError:
                skipped += 1
                continue
            ms = int(when.timestamp() * 1000)
            cid = chat_store.get_or_create_direct(sender, receiver)
            mid = chat_store.push_id(ms, rng=random.Random(old_key))  # same old key -> same new id
            db.reference(f"messages/{cid}/{mid}").set({"sender": sender, "text": text, "created_at": ms,
                                                       "client_id": f"migrated:{old_key}"})
            entry = per_conversation.setdefault(cid, {"members": (sender, receiver), "last": None, "messages": []})
            entry["messages"].append((ms, sender, m.get("timestamp", "")))
            if entry["last"] is None or ms > entry["last"][0]:
                entry["last"] = (ms, sender, text)
            moved += 1

        roll_by_uid = {uid: roll for roll, uid in uid_by_roll.items()}
        for cid, entry in per_conversation.items():
            last_ms, last_sender, last_text = entry["last"]
            for me in entry["members"]:
                other = next(u for u in entry["members"] if u != me)
                # Old read marker: chat_reads/<my roll>/<their roll> = timestamp string
                read_marker = (reads.get(roll_by_uid.get(me)) or {}).get(roll_by_uid.get(other), "")
                unread = sum(1 for ms, s, stamp in entry["messages"] if s != me and stamp > read_marker)
                last_read = 0
                if read_marker:
                    try:
                        last_read = int(datetime.datetime.strptime(read_marker, OLD_TIME_FORMAT).timestamp() * 1000)
                    except ValueError:
                        pass
                db.reference(f"user_conversations/{me}/{cid}").update({
                    "with": other, "updated_at": last_ms, "last_text": last_text[:120], "last_sender": last_sender,
                    "last_at": last_ms, "unread": unread, "last_read_at": last_read})
            db.reference(f"conversations/{cid}").update({"updated_at": last_ms})

        self.stdout.write(self.style.SUCCESS(
            f"Migrated {moved} message(s) into {len(per_conversation)} conversation(s); skipped {skipped}."))
