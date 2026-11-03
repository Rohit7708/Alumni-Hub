"""Real-time chat over WebSockets (Django Channels + Redis).

One connection per browser tab at /ws/chat/. Each connection joins the group
"user_<uid>", and every event for a user (new message, typing, read receipt,
presence) is sent to that group, so it reaches all of the user's open tabs.

Client -> server                                   Server -> client
{type: "message", conversation, text, client_id}   {type: "ack", client_id, message}
{type: "typing", conversation, is_typing}          {type: "message", message}
{type: "read", conversation}                       {type: "typing", conversation, user, is_typing}
{type: "ping"}                                     {type: "read", conversation, user, at}
                                                   {type: "presence", user, online, last_seen}
                                                   {type: "pong"} / {type: "error", code, client_id}

Close codes: 4001 = not signed in / session ended (don't reconnect).
"""
import asyncio
import time

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from . import chat_store, presence
from .ws_auth import member_from_session_key

SESSION_RECHECK_SECONDS = 60
CLOSE_UNAUTHENTICATED = 4001


def _io(fn):
    """Run a blocking Firebase call off the event loop."""
    return sync_to_async(fn, thread_sensitive=False)


def user_group(uid):
    return f"user_{uid}"


class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        member = self.scope.get("member")
        if not member:
            await self.accept()
            await self.close(code=CLOSE_UNAUTHENTICATED)
            return
        self.member = member
        self.uid = member["uid"]
        self.session_checked_at = time.monotonic()
        self.memberships = {}  # conversation id -> member uids (cached for this connection)
        # Messages are saved one at a time, in order, by a worker task, so typing, read receipts
        # and presence events never wait behind a message that is still being written
        self.send_queue = asyncio.Queue()
        self.reads_in_flight, self.reads_again = set(), set()
        self.worker = asyncio.create_task(self.save_messages())
        await self.channel_layer.group_add(user_group(self.uid), self.channel_name)
        await self.accept()
        if await presence.tab_connected(self.uid, self.channel_name):
            await self.broadcast_presence(online=True)

    async def disconnect(self, code):
        if not getattr(self, "uid", None):
            return
        await self.send_queue.put(None)  # the worker finishes saving accepted messages, then stops
        await self.channel_layer.group_discard(user_group(self.uid), self.channel_name)
        if await presence.tab_disconnected(self.uid, self.channel_name):
            seen = chat_store.now_ms()
            await _io(presence.set_last_seen)(self.uid, seen)
            await self.broadcast_presence(online=False, last_seen=seen)

    # ---------- client -> server ----------

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            return
        if not await self.session_still_valid():
            await self.close(code=CLOSE_UNAUTHENTICATED)
            return
        kind = content.get("type")
        if kind == "ping":
            await presence.heartbeat(self.uid, self.channel_name)
            await self.send_json({"type": "pong"})
        elif kind == "message":
            await self.handle_message(content)
        elif kind == "typing":
            await self.handle_typing(content)
        elif kind == "read":
            await self.handle_read(content)
        else:
            await self.send_json({"type": "error", "code": "unknown_type"})

    async def handle_message(self, content):
        client_id = str(content.get("client_id") or "")[:64]
        cid = content.get("conversation")
        text = content.get("text")
        text = text.strip() if isinstance(text, str) else ""
        if not text or len(text) > chat_store.MAX_MESSAGE_LENGTH:
            return await self.error("invalid_message", client_id)
        members = await self.conversation_members(cid)
        if self.uid not in members:
            return await self.error("not_a_member", client_id)
        if not await presence.claim_client_id(self.uid, client_id):
            return await self.send_json({"type": "ack", "client_id": client_id, "duplicate": True})
        if not await presence.allow_message(self.uid):   # counted on arrival, so bursts are limited
            return await self.error("rate_limited", client_id)
        await self.send_queue.put((cid, text, client_id, members))

    async def save_messages(self):
        """Saves accepted messages in order. Keeps going after the tab closes, so nothing accepted is lost."""
        while True:
            item = await self.send_queue.get()
            if item is None:
                return
            cid, text, client_id, members = item
            try:
                message = await _io(chat_store.add_message)(cid, self.uid, text, client_id, members)
            except Exception:
                await self.send_safely({"type": "error", "code": "not_saved", "client_id": client_id})
                continue
            await self.send_safely({"type": "ack", "client_id": client_id, "message": message})
            await self.send_to_users(members, {"type": "message", "message": message})  # incl. the sender's other tabs
            asyncio.ensure_future(_io(chat_store.bump_unread)(cid, self.uid, members))

    async def send_safely(self, payload):
        try:
            await self.send_json(payload)
        except Exception:
            pass  # this tab is already closed

    async def handle_typing(self, content):
        cid = content.get("conversation")
        members = await self.conversation_members(cid)
        if self.uid in members:
            await self.send_to_users(members - {self.uid}, {"type": "typing", "conversation": cid, "user": self.uid,
                                                             "is_typing": bool(content.get("is_typing"))})

    async def handle_read(self, content):
        cid = content.get("conversation")
        members = await self.conversation_members(cid)
        if self.uid not in members:
            return
        # Saved in the background; a burst of read receipts for one chat collapses into one or two writes
        if cid in self.reads_in_flight:
            self.reads_again.add(cid)
            return
        self.reads_in_flight.add(cid)
        asyncio.ensure_future(self.save_read(cid, members))

    async def save_read(self, cid, members):
        try:
            while True:
                self.reads_again.discard(cid)
                at = await _io(chat_store.mark_read)(cid, self.uid)
                await self.send_to_users(members, {"type": "read", "conversation": cid, "user": self.uid, "at": at})
                if cid not in self.reads_again:
                    break
        finally:
            self.reads_in_flight.discard(cid)

    # ---------- server -> client ----------

    async def chat_event(self, event):
        await self.send_json(event["payload"])

    async def chat_logout(self, event):
        await self.close(code=CLOSE_UNAUTHENTICATED)

    # ---------- helpers ----------

    async def error(self, code, client_id=""):
        await self.send_json({"type": "error", "code": code, "client_id": client_id})

    async def send_to_users(self, uids, payload):
        for uid in uids:
            await self.channel_layer.group_send(user_group(uid), {"type": "chat.event", "payload": payload})

    async def conversation_members(self, cid):
        if not chat_store.valid_conversation_id(cid):
            return set()
        if cid not in self.memberships:
            self.memberships[cid] = await _io(chat_store.members)(cid)
        return self.memberships[cid]

    async def broadcast_presence(self, online, last_seen=None):
        partners = await _io(chat_store.partners)(self.uid)
        await self.send_to_users(partners, {"type": "presence", "user": self.uid, "online": online,
                                            "last_seen": last_seen})

    async def session_still_valid(self):
        """Long-lived sockets re-check the session, so logging out or expiry ends them too."""
        if time.monotonic() - self.session_checked_at < SESSION_RECHECK_SECONDS:
            return True
        current = await _io(member_from_session_key)(self.member["session_key"])
        self.session_checked_at = time.monotonic()
        return bool(current) and current["uid"] == self.uid
