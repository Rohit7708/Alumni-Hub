from django.test import SimpleTestCase, override_settings
from django.urls import get_resolver, URLPattern, URLResolver


def _routes(resolver=None, prefix=""):
    for p in (resolver or get_resolver()).url_patterns:
        if isinstance(p, URLResolver):
            yield from _routes(p, prefix + str(p.pattern))
        elif isinstance(p, URLPattern) and p.callback.__module__.startswith("myapp"):
            yield prefix + str(p.pattern), p.callback


def _sign_in(client, uid, role, roll=None, account_checked_at=None):
    import time
    session = client.session
    session.update({'uid': uid, 'role': role, 'roll': roll, 'auth_time': time.time(),
                    'account_checked_at': time.time() if account_checked_at is None else account_checked_at})
    session.save()
    # Cookie-based sessions: the cookie itself carries the (signed) session data
    from django.conf import settings
    client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key


# No SQL database and no real Firebase in tests: sessions live in signed cookies here
@override_settings(SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies")
class AuthorizationTests(SimpleTestCase):
    def test_every_url_is_public_or_protected(self):
        unmarked = [route for route, view in _routes() if not hasattr(view, "auth_roles")]
        self.assertEqual(unmarked, [], "Mark these views @public or @login_required")

    def test_protected_pages_redirect_when_signed_out(self):
        for url in ["/home/", "/alumni/home/", "/faculty/home/", "/messages/", "/directory/", "/profile/edit/"]:
            response = self.client.get(url)
            self.assertRedirects(response, "/login/", fetch_redirect_response=False, msg_prefix=url)

    def test_api_returns_401_when_signed_out(self):
        self.assertEqual(self.client.get("/messages/c_AliceAndBobConversation1/history/").status_code, 401)

    def test_no_route_puts_a_user_id_in_the_url(self):
        offenders = [route for route, view in _routes()
                     if ("<session_id>" in route or "<uid>" in route or "<sender>" in route)
                     and not view.__name__.startswith("legacy_")]
        self.assertEqual(offenders, [], "Get the user from the session, not the URL")

    def test_old_urls_redirect_and_ignore_the_id_in_them(self):
        # An old link with *someone else's* id just goes to your own page (which needs signing in)
        for old, new in [("/welcome_msg/someone-else/", "/home/"), ("/alumni_updateprofile/someone-else/", "/alumni/profile/edit/"),
                         ("/faculty_mainpage/x/", "/faculty/home/"), ("/jobs/x/", "/jobs/x/"),
                         ("/room/x/R2/R3/", "/messages/with/R3/"), ("/chat/x/R2/R3/", "/messages/with/R3/"),
                         ("/alumni_detailcard/x/R9/A/B/2020/a@b.c/d@e.f/123/", "/alumni/students/R9/"),
                         ("/st_notification_detail/x/E1/T/2026-01-01/2026-01-02/D/", "/events/E1/"),
                         ("/job_details/x/P1/Dev/2/Desc/2026-01-01/", "/jobs/P1/"),
                         ("/result/5/x/", "/quiz/5/result/"), ("/alumni_notification/x/?tab=mine", "/alumni/events/?tab=mine")]:
            if old == "/jobs/x/":
                continue  # same shape as the new job page; job_detail sends your own id to the list
            self.assertRedirects(self.client.get(old), new, fetch_redirect_response=False, msg_prefix=old)

    def test_roles_are_enforced(self):
        _sign_in(self.client, "me", "student", roll="R1")
        self.assertEqual(self.client.get("/faculty/home/").status_code, 403)
        self.assertEqual(self.client.get("/alumni/home/").status_code, 403)

    def test_conversation_history_needs_membership(self):
        from unittest import mock
        from myapp import chat_store
        _sign_in(self.client, "me", "student", roll="R1")
        with mock.patch.object(chat_store, "is_member", return_value=False):
            self.assertEqual(self.client.get("/messages/c_AliceAndBobConversation1/history/").status_code, 404)

    def test_session_never_stores_firebase_tokens(self):
        from unittest import mock
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory
        from myapp import auth
        request = RequestFactory().get("/")
        request.session = SessionStore()
        user = {"localId": "me", "idToken": "ID-TOKEN", "refreshToken": "REFRESH-TOKEN"}
        with mock.patch.object(auth.admin_auth, "verify_id_token", return_value={"uid": "me", "auth_time": 1}):
            auth.start_session(request, user, "student", roll="R1")
        stored = repr(dict(request.session.items()))
        self.assertNotIn("ID-TOKEN", stored)
        self.assertNotIn("REFRESH-TOKEN", stored)

    def test_revoked_or_disabled_accounts_are_signed_out(self):
        from types import SimpleNamespace
        from unittest import mock
        from myapp import auth
        for account in [SimpleNamespace(disabled=True, tokens_valid_after_timestamp=0),
                        SimpleNamespace(disabled=False, tokens_valid_after_timestamp=2_000_000_000_000)]:
            _sign_in(self.client, "me", "student", roll="R1", account_checked_at=0)  # forces a re-check
            with mock.patch.object(auth.admin_auth, "get_user", return_value=account):
                response = self.client.get("/directory/")
            self.assertRedirects(response, "/login/", fetch_redirect_response=False)

    def test_public_pages_open(self):
        # Called directly: Django 4.2's test client can't copy template contexts on Python 3.14
        from django.test import RequestFactory
        from django.urls import resolve
        for url in ["/login/", "/signUp/", "/forgot_password/"]:
            response = resolve(url).func(RequestFactory().get(url))
            self.assertEqual(response.status_code, 200, url)


class StoreKeyTests(SimpleTestCase):
    def test_keys_cannot_escape_their_path(self):
        from myapp.store import _key
        self.assertEqual(_key("JSZFYbpmicYVnUAJQuEVIuDDzql2"), "JSZFYbpmicYVnUAJQuEVIuDDzql2")
        for bad in ["../sessions", "a/b", "a.b", "a#b", "a$b", "a[b]", ""]:
            self.assertIsNone(_key(bad), bad)


class DashboardTests(SimpleTestCase):
    def _fake_db(self, data):
        from unittest import mock
        from myapp import dashboard

        def get(path):
            node = data
            for part in path.split("/"):
                node = (node or {}).get(part)
            return node
        return mock.patch.object(dashboard, "_get", side_effect=get)

    def test_weekly_leaderboard_uses_points_log(self):
        import datetime
        from myapp import dashboard
        now = datetime.datetime.now(datetime.timezone.utc)
        data = {
            "points": {"a": {"point": 50}, "b": {"point": 10}},
            "points_log": {
                "a": {"x": {"points": 50, "at": (now - datetime.timedelta(days=40)).isoformat()}},
                "b": {"y": {"points": 10, "at": (now - datetime.timedelta(days=1)).isoformat()}},
            },
        }
        users = {"a": {}, "b": {}}
        with self._fake_db(data):
            self.assertEqual(dashboard.leaderboard(users, "all"), [("a", 50), ("b", 10)])
            self.assertEqual(dashboard.leaderboard(users, "week"), [("b", 10)])

    def test_profile_completion(self):
        from myapp import dashboard
        full = {k: "x" for k, _ in dashboard.PROFILE_FIELDS}
        self.assertEqual(dashboard.profile_completion(full, True), (100, []))
        percent, missing = dashboard.profile_completion({**full, "phone": ""}, False)
        self.assertEqual(missing, ["phone", "profile photo"])
        self.assertEqual(percent, 78)


class ChatStoreTests(SimpleTestCase):
    def test_push_ids_sort_by_time(self):
        from myapp.chat_store import push_id
        ids = [push_id(ms) for ms in (1_700_000_000_000, 1_700_000_000_001, 1_800_000_000_000)]
        self.assertEqual(ids, sorted(ids))
        self.assertTrue(all(len(i) == 20 for i in ids))

    def test_conversation_ids_are_random_and_validated(self):
        from myapp import chat_store
        ids = {chat_store.new_conversation_id() for _ in range(50)}
        self.assertEqual(len(ids), 50)
        self.assertTrue(all(chat_store.valid_conversation_id(i) for i in ids))
        self.assertTrue(chat_store.valid_conversation_id("c_AliceAndBobConversation1"))
        for bad in ["../x", "c_short", "dm_alice_bob", "c_" + "a" * 23 + "/", "c_" + "a" * 23 + ".", ""]:
            self.assertFalse(chat_store.valid_conversation_id(bad), bad)
        with self.assertRaises(ValueError):
            chat_store.get_or_create_direct("same", "same")


@override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
class ChatSocketTests(SimpleTestCase):
    """WebSocket consumer with Firebase and Redis replaced by in-memory fakes."""

    def setUp(self):
        from unittest import mock
        from myapp import chat_store, presence
        self.saved = []
        self.read_marks = []

        def add_message(cid, sender, text, client_id="", conversation_members=None):
            message = {"id": chat_store.push_id(), "conversation": cid, "sender": sender, "text": text,
                       "created_at": 1, "client_id": client_id}
            self.saved.append(message)
            return message

        self.sent_ids = set()

        async def claim(uid, client_id):
            if client_id in self.sent_ids:
                return False
            self.sent_ids.add(client_id)
            return True

        self.rate_ok = True

        async def allow(uid):
            return self.rate_ok

        async def no_presence(*args):
            return False

        patches = [
            mock.patch.object(chat_store, "members", side_effect=lambda cid: {"alice", "bob"} if cid == "c_AliceAndBobConversation1" else set()),
            mock.patch.object(chat_store, "add_message", side_effect=add_message),
            mock.patch.object(chat_store, "mark_read", side_effect=lambda cid, uid: self.read_marks.append((cid, uid)) or 5),
            mock.patch.object(chat_store, "partners", return_value=set()),
            mock.patch.object(chat_store, "bump_unread", return_value=None),
            mock.patch.object(presence, "claim_client_id", side_effect=claim),
            mock.patch.object(presence, "allow_message", side_effect=allow),
            mock.patch.object(presence, "tab_connected", side_effect=no_presence),
            mock.patch.object(presence, "tab_disconnected", side_effect=no_presence),
            mock.patch.object(presence, "heartbeat", side_effect=no_presence),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _socket(self, uid):
        from channels.routing import URLRouter
        from channels.testing import WebsocketCommunicator
        from myapp.routing import websocket_urlpatterns
        comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/chat/")
        comm.scope["member"] = {"uid": uid, "role": "student", "roll": uid.upper(), "session_key": "k"} if uid else None
        return comm

    async def test_signed_out_socket_is_closed_with_4001(self):
        comm = self._socket(None)
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        self.assertEqual((await comm.receive_output())["code"], 4001)

    async def test_message_reaches_the_other_member_and_sender_gets_ack(self):
        alice, bob = self._socket("alice"), self._socket("bob")
        await alice.connect()
        await bob.connect()
        await alice.send_json_to({"type": "message", "conversation": "c_AliceAndBobConversation1", "text": "  hi bob  ", "client_id": "c1"})
        ack = await alice.receive_json_from()
        self.assertEqual((ack["type"], ack["client_id"], ack["message"]["text"]), ("ack", "c1", "hi bob"))
        got = await bob.receive_json_from()
        self.assertEqual((got["type"], got["message"]["text"], got["message"]["sender"]), ("message", "hi bob", "alice"))
        await alice.disconnect()
        await bob.disconnect()

    async def test_retry_with_same_client_id_is_not_stored_twice(self):
        alice = self._socket("alice")
        await alice.connect()
        for _ in range(2):
            await alice.send_json_to({"type": "message", "conversation": "c_AliceAndBobConversation1", "text": "once", "client_id": "same"})
        events = [await alice.receive_json_from() for _ in range(3)]
        kinds = sorted((e["type"], bool(e.get("duplicate"))) for e in events)
        # one real ack, one broadcast copy for alice's own tabs, one "already got it" ack for the retry
        self.assertEqual(kinds, [("ack", False), ("ack", True), ("message", False)])
        self.assertEqual(len(self.saved), 1)
        await alice.disconnect()

    async def test_non_member_cannot_post_or_mark_read(self):
        eve = self._socket("eve")
        await eve.connect()
        await eve.send_json_to({"type": "message", "conversation": "c_AliceAndBobConversation1", "text": "sneaky", "client_id": "x"})
        self.assertEqual((await eve.receive_json_from())["code"], "not_a_member")
        await eve.send_json_to({"type": "read", "conversation": "c_AliceAndBobConversation1"})
        await eve.send_json_to({"type": "message", "conversation": "../sessions", "text": "x", "client_id": "y"})
        self.assertEqual((await eve.receive_json_from())["code"], "not_a_member")
        self.assertEqual(self.saved, [])
        self.assertEqual(self.read_marks, [])
        await eve.disconnect()

    async def test_invalid_and_rate_limited_messages_are_rejected(self):
        alice = self._socket("alice")
        await alice.connect()
        for text in ["", "   ", "x" * 2001, 123]:
            await alice.send_json_to({"type": "message", "conversation": "c_AliceAndBobConversation1", "text": text, "client_id": f"t{text!r}"[:30]})
            self.assertEqual((await alice.receive_json_from())["code"], "invalid_message")
        self.rate_ok = False
        await alice.send_json_to({"type": "message", "conversation": "c_AliceAndBobConversation1", "text": "spam", "client_id": "r1"})
        self.assertEqual((await alice.receive_json_from())["code"], "rate_limited")
        self.assertEqual(self.saved, [])
        await alice.disconnect()

    async def test_typing_and_read_receipts_go_to_the_other_member(self):
        alice, bob = self._socket("alice"), self._socket("bob")
        await alice.connect()
        await bob.connect()
        await alice.send_json_to({"type": "typing", "conversation": "c_AliceAndBobConversation1", "is_typing": True})
        typing = await bob.receive_json_from()
        self.assertEqual((typing["type"], typing["user"], typing["is_typing"]), ("typing", "alice", True))
        self.assertTrue(await alice.receive_nothing())  # no echo of your own typing
        await bob.send_json_to({"type": "read", "conversation": "c_AliceAndBobConversation1"})
        receipt = await alice.receive_json_from()
        self.assertEqual((receipt["type"], receipt["user"]), ("read", "bob"))
        self.assertEqual(self.read_marks, [("c_AliceAndBobConversation1", "bob")])
        await alice.disconnect()
        await bob.disconnect()


class WorkDetailsTests(SimpleTestCase):
    def test_work_details_are_public_for_alumni_only(self):
        from myapp.portal import public_profile
        alumnus = public_profile({"role": "alumni", "workingat": "Zoho", "designation": "Engineer"})
        student = public_profile({"role": "student", "workingat": "Zoho", "designation": "Engineer"})
        self.assertEqual((alumnus["workingat"], alumnus["designation"]), ("Zoho", "Engineer"))
        self.assertEqual((student["workingat"], student["designation"]), ("", ""))

    def test_directory_lists_you_first(self):
        from unittest import mock
        from myapp import portal
        users = {"a": {"role": "alumni", "firstname": "Aaron"}, "b": {"role": "student", "firstname": "Bea"},
                 "me": {"role": "student", "firstname": "Zed"}}
        with mock.patch.object(portal, "all_users", return_value=users), mock.patch.object(portal, "_photos", return_value={}):
            names = [p["name"] for p in portal.directory(me="me")["people"]]
            self.assertEqual(names, ["Zed", "Aaron", "Bea"])
            # a filter that excludes you leaves you out
            self.assertEqual([p["name"] for p in portal.directory(role="alumni", me="me")["people"]], ["Aaron"])
