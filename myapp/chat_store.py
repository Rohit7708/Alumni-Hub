"""Conversation-based chat storage in the Firebase Realtime Database.

    conversations/<cid>                {type, members: {uid: true}, created_at, updated_at}
    direct_conversations/<uidA>_<uidB> <cid>   (index: the one direct chat per pair, uids sorted)
    messages/<cid>/<message id>        {sender, text, created_at, client_id}
    user_conversations/<uid>/<cid>     {with, updated_at, last_text, last_sender, last_at, unread, last_read_at}

Reading a chat touches only that chat, and the inbox and unread badge read one
small per-user node, so cost doesn't grow with the total number of messages.
Conversation ids are random (c_ + 24 characters), so URLs never reveal who is in a
chat. Message ids are Firebase-style push ids generated from the server clock, so they
sort in time order and support paging by key. Users are identified by Firebase
uid (not roll number). Only the server (Admin SDK) can reach these paths.
"""
import random
import re
import secrets
import threading
import time

from firebase_admin import db

from . import firebase  # noqa: F401  initializes the Firebase Admin SDK

MAX_MESSAGE_LENGTH = 2000
PAGE_SIZE = 50

_PUSH_CHARS = "-0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijklmnopqrstuvwxyz"
_UID = re.compile(r"^[A-Za-z0-9]{1,128}$")
_CID = re.compile(r"^c_[A-Za-z0-9_-]{24}$")
_MID = re.compile(r"^[-0-9A-Za-z_]{20}$")


def now_ms():
    return int(time.time() * 1000)


_push_lock = threading.Lock()
_last_push_ms = None
_last_rand = [0] * 12


def push_id(ms=None, rng=None):
    """A Firebase-compatible push id: 8 time characters + 12 random, sorted by creation time.

    Like Firebase's own algorithm, ids made in the same millisecond reuse the previous
    random part plus one, so they still sort in the order they were created.
    `rng` (e.g. random.Random(seed)) gives a reproducible id instead, for migrations.
    """
    global _last_push_ms, _last_rand
    ms = now_ms() if ms is None else int(ms)
    stamp, t = [], ms
    for _ in range(8):
        stamp.append(_PUSH_CHARS[t % 64])
        t //= 64
    if rng is not None:
        rand = [rng.randrange(64) for _ in range(12)]
    else:
        with _push_lock:
            if ms == _last_push_ms:
                i = 11
                while i >= 0 and _last_rand[i] == 63:   # carry, like adding one to a base-64 number
                    _last_rand[i] = 0
                    i -= 1
                if i >= 0:
                    _last_rand[i] += 1
            else:
                _last_push_ms = ms
                _last_rand = [random.randrange(64) for _ in range(12)]
            rand = list(_last_rand)
    return "".join(reversed(stamp)) + "".join(_PUSH_CHARS[n] for n in rand)


def valid_uid(uid):
    return bool(uid) and bool(_UID.match(str(uid)))


def valid_conversation_id(cid):
    return bool(cid) and bool(_CID.match(str(cid)))


def _pair_key(uid_a, uid_b):
    return "_".join(sorted([uid_a, uid_b]))


def new_conversation_id():
    return "c_" + secrets.token_urlsafe(18)  # 24 URL-safe characters, unguessable


# ---------- Conversations ----------

def get_or_create_direct(uid_a, uid_b):
    """The one direct conversation between two users (created on first use)."""
    if not (valid_uid(uid_a) and valid_uid(uid_b)) or uid_a == uid_b:
        raise ValueError("A conversation needs two different users")
    candidate = new_conversation_id()
    # The pair index makes concurrent "start chat" clicks agree on a single conversation
    cid = db.reference(f"direct_conversations/{_pair_key(uid_a, uid_b)}").transaction(
        lambda current: current or candidate)
    now = now_ms()
    record = {"type": "direct", "members": {uid_a: True, uid_b: True}, "created_at": now, "updated_at": now}
    db.reference(f"conversations/{cid}").transaction(lambda current: record if current is None else current)
    for me, other in ((uid_a, uid_b), (uid_b, uid_a)):
        ref = db.reference(f"user_conversations/{me}/{cid}")
        ref.transaction(lambda current, other=other: current if current else
                        {"with": other, "updated_at": now, "unread": 0, "last_read_at": 0})
    return cid


def members(cid):
    if not valid_conversation_id(cid):
        return set()
    return set((db.reference(f"conversations/{cid}/members").get() or {}).keys())


def is_member(cid, uid):
    return valid_uid(uid) and uid in members(cid)


# ---------- Messages ----------

def add_message(cid, sender, text, client_id="", conversation_members=None):
    """Store a message and update every member's inbox in a single write. Returns the message."""
    member_ids = conversation_members or members(cid)
    now = now_ms()
    mid = push_id(now)
    message = {"sender": sender, "text": text, "created_at": now, "client_id": str(client_id)[:64]}
    updates = {f"messages/{cid}/{mid}": message, f"conversations/{cid}/updated_at": now}
    preview = text[:120]
    for uid in member_ids:
        base = f"user_conversations/{uid}/{cid}"
        others = [m for m in member_ids if m != uid]
        updates.update({f"{base}/updated_at": now, f"{base}/last_text": preview,
                        f"{base}/last_sender": sender, f"{base}/last_at": now})
        if others:
            updates[f"{base}/with"] = others[0]
    updates[f"user_conversations/{sender}/{cid}/last_read_at"] = now
    db.reference().update(updates)
    return {"id": mid, "conversation": cid, **message}


def bump_unread(cid, sender, member_ids):
    """Increment the unread counter of everyone except the sender (done after delivery)."""
    for uid in member_ids:
        if uid != sender:
            db.reference(f"user_conversations/{uid}/{cid}/unread").transaction(lambda n: (n or 0) + 1)


def recent_messages(cid, before=None, limit=PAGE_SIZE):
    """Up to `limit` messages before message id `before` (or the latest), oldest first."""
    query = db.reference(f"messages/{cid}").order_by_key()
    if before:
        if not _MID.match(before):
            return [], False
        query = query.end_at(before)
    rows = query.limit_to_last(limit + 1).get() or {}
    items = [{"id": k, "conversation": cid, **v} for k, v in rows.items() if k != before]
    items.sort(key=lambda m: m["id"])
    has_more = len(items) > limit
    return items[-limit:], has_more


# ---------- Read state / inbox ----------

def mark_read(cid, uid):
    now = now_ms()
    db.reference(f"user_conversations/{uid}/{cid}").update({"last_read_at": now, "unread": 0})
    return now


def last_read_at(cid, uid):
    return int(db.reference(f"user_conversations/{uid}/{cid}/last_read_at").get() or 0)


def inbox(uid, include_empty=False):
    if not valid_uid(uid):
        return []
    rows = db.reference(f"user_conversations/{uid}").get() or {}
    # A chat shows up once it has a message: opening a "Message" link alone never
    # puts an empty conversation in the other person's inbox
    items = [{"id": cid, **(row or {})} for cid, row in rows.items()
             if row and (include_empty or row.get("last_at"))]
    items.sort(key=lambda r: r.get("updated_at") or 0, reverse=True)
    return items


def total_unread(uid):
    return sum(int(r.get("unread") or 0) for r in inbox(uid))


def partners(uid):
    """Everyone you have a conversation with (including ones with no messages yet), for presence updates."""
    return {r.get("with") for r in inbox(uid, include_empty=True) if r.get("with")}
