"""Chat with the real data layer and consumer (in-memory Firebase, in-memory channel layer)."""
from asgiref.sync import sync_to_async
from django.test import override_settings

from myapp import chat_store

from .base import ALUMNUS, FACULTY, STUDENT, STUDENT2, AppTestCase


class ChatPagesTests(AppTestCase):
    def test_start_a_chat_from_a_roll_number(self):
        self.login(STUDENT)
        response = self.client.get("/messages/with/19MX050/")
        cid = response["Location"].strip("/").split("/")[-1]
        self.assertTrue(chat_store.valid_conversation_id(cid))
        self.assertNotIn(STUDENT["uid"], response["Location"])
        self.assertEqual(chat_store.members(cid), {STUDENT["uid"], ALUMNUS["uid"]})
        # the same pair always gets the same conversation
        self.assertEqual(self.client.get("/messages/with/19MX050/")["Location"], response["Location"])
        self.assertNewPage(self.client.get(f"/messages/{cid}/"), STUDENT)

    def test_empty_chats_stay_out_of_the_inbox(self):
        self.login(STUDENT)
        self.client.get("/messages/with/19MX050/")
        self.assertEqual(chat_store.inbox(ALUMNUS["uid"]), [])
        cid = chat_store.get_or_create_direct(STUDENT["uid"], ALUMNUS["uid"])
        chat_store.add_message(cid, STUDENT["uid"], "Hello")
        self.assertEqual([r["id"] for r in chat_store.inbox(ALUMNUS["uid"])], [cid])

    def test_outsiders_cannot_read_a_conversation(self):
        cid = chat_store.get_or_create_direct(STUDENT["uid"], ALUMNUS["uid"])
        chat_store.add_message(cid, STUDENT["uid"], "private")
        self.login(STUDENT2)
        self.assertEqual(self.client.get(f"/messages/{cid}/").status_code, 404)
        self.assertEqual(self.client.get(f"/messages/{cid}/history/").status_code, 404)

    def test_history_pages_backwards(self):
        cid = chat_store.get_or_create_direct(STUDENT["uid"], ALUMNUS["uid"])
        ids = [chat_store.add_message(cid, STUDENT["uid"], f"m{i}")["id"] for i in range(60)]
        latest, more = chat_store.recent_messages(cid)
        self.assertEqual(([m["text"] for m in latest][:1], len(latest), more), (["m10"], 50, True))
        self.login(STUDENT)
        older = self.client.get(f"/messages/{cid}/history/?before={latest[0]['id']}").json()
        self.assertEqual(([m["text"] for m in older["messages"]][0], len(older["messages"]), older["has_more"]), ("m0", 10, False))

    def test_unread_counts_and_reading(self):
        cid = chat_store.get_or_create_direct(STUDENT["uid"], ALUMNUS["uid"])
        members = chat_store.members(cid)
        for text in ("one", "two"):
            chat_store.add_message(cid, STUDENT["uid"], text, conversation_members=members)
            chat_store.bump_unread(cid, STUDENT["uid"], members)
        self.assertEqual(chat_store.total_unread(ALUMNUS["uid"]), 2)
        self.assertEqual(chat_store.total_unread(STUDENT["uid"]), 0)
        self.login(ALUMNUS)
        self.assertContains(self.client.get("/messages/"), 'aria-label="unread">2')
        self.client.get(f"/messages/{cid}/")                     # opening the chat reads it
        self.assertEqual(chat_store.total_unread(ALUMNUS["uid"]), 0)

    def test_faculty_have_no_messages(self):
        self.login(FACULTY)
        self.assertEqual(self.client.get("/messages/").status_code, 403)
        self.assertEqual(self.client.get("/messages/with/21MX101/").status_code, 403)


@override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
class ChatRealtimeTests(AppTestCase):
    def _socket(self, person):
        from channels.routing import URLRouter
        from channels.testing import WebsocketCommunicator
        from myapp.routing import websocket_urlpatterns
        comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/chat/")
        comm.scope["member"] = {"uid": person["uid"], "role": person["role"], "roll": person["roll"], "session_key": "k"}
        return comm

    async def test_message_is_stored_delivered_and_read(self):
        cid = await sync_to_async(chat_store.get_or_create_direct)(STUDENT["uid"], ALUMNUS["uid"])
        asha, chitra = self._socket(STUDENT), self._socket(ALUMNUS)
        await asha.connect()
        await chitra.connect()
        await asha.send_json_to({"type": "message", "conversation": cid, "text": "Hi ma'am", "client_id": "c-1"})
        seen = {}
        for _ in range(2):
            event = await asha.receive_json_from(timeout=5)
            seen[event["type"]] = event
        self.assertEqual(seen["ack"]["message"]["text"], "Hi ma'am")
        delivered = await chitra.receive_json_from(timeout=5)
        while delivered["type"] != "message":            # presence events may arrive first
            delivered = await chitra.receive_json_from(timeout=5)
        self.assertEqual((delivered["message"]["sender"], delivered["message"]["text"]), (STUDENT["uid"], "Hi ma'am"))
        stored, _ = await sync_to_async(chat_store.recent_messages)(cid)
        self.assertEqual([m["text"] for m in stored], ["Hi ma'am"])

        await chitra.send_json_to({"type": "read", "conversation": cid})
        receipt = await asha.receive_json_from(timeout=5)
        while receipt["type"] != "read":
            receipt = await asha.receive_json_from(timeout=5)
        self.assertEqual(receipt["user"], ALUMNUS["uid"])
        await asha.disconnect()
        await chitra.disconnect()

    async def test_presence_tells_your_chat_partners(self):
        await sync_to_async(chat_store.get_or_create_direct)(STUDENT["uid"], ALUMNUS["uid"])
        asha = self._socket(STUDENT)
        await asha.connect()
        chitra = self._socket(ALUMNUS)
        await chitra.connect()
        online = await asha.receive_json_from(timeout=5)
        self.assertEqual((online["type"], online["user"], online["online"]), ("presence", ALUMNUS["uid"], True))
        await chitra.disconnect()
        offline = await asha.receive_json_from(timeout=5)
        self.assertEqual((offline["user"], offline["online"]), (ALUMNUS["uid"], False))
        self.assertTrue(offline["last_seen"])
        await asha.disconnect()


class PushIdTests(AppTestCase):
    def test_ids_made_in_the_same_millisecond_keep_creation_order(self):
        ids = [chat_store.push_id(1_800_000_000_000) for _ in range(500)]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(len(set(ids)), 500)

    def test_seeded_ids_are_reproducible(self):
        import random
        self.assertEqual(chat_store.push_id(1, rng=random.Random("k")), chat_store.push_id(1, rng=random.Random("k")))


class SocketAuthTests(AppTestCase):
    """The WebSocket is authenticated from the same session cookie as the pages."""

    def test_member_from_a_real_signed_in_session(self):
        from django.conf import settings
        from myapp.ws_auth import member_from_session_key
        self.login(STUDENT)
        key = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        member = member_from_session_key(key)
        self.assertEqual((member["uid"], member["role"], member["roll"]), (STUDENT["uid"], "student", "21MX101"))

    def test_no_socket_for_faculty_signed_out_or_bad_keys(self):
        from django.conf import settings
        from myapp.ws_auth import member_from_session_key
        self.assertIsNone(member_from_session_key(None))
        self.assertIsNone(member_from_session_key("not-a-real-session-key"))
        self.login(FACULTY)
        self.assertIsNone(member_from_session_key(self.client.cookies[settings.SESSION_COOKIE_NAME].value))

    def test_session_ends_after_logout(self):
        from django.conf import settings
        from myapp.ws_auth import member_from_session_key
        self.login(STUDENT)
        key = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.client.get("/logout/")
        self.assertIsNone(member_from_session_key(key))
