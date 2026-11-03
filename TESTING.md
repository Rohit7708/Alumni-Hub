# Testing AlumniHub

Two automated suites. Neither needs the real Firebase project, Redis or any secrets:
both run the real app against in-memory fakes of Firebase (database, Storage, Auth)
and of the Redis chat presence store (`myapp/testing/fakes.py`), loaded with demo
accounts and data (`myapp/testing/seed.py`).

## Setup

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium      # only for the browser tests
```

## App tests (fast, ~1 second)

```bash
python manage.py test myapp                # uses pracitice.settings_test automatically
coverage run manage.py test myapp && coverage report
```

| File | Covers |
|---|---|
| `myapp/tests/test_pages.py` | every page for every role loads with the new layout, no user ids in links, role restrictions, sign-in redirects |
| `myapp/tests/test_flows.py` | sign-in/out, sessions, disabled accounts, sign-up, password reset, profile editing (incl. alumni-only work details, photo uploads), events, jobs, interview experiences, quizzes (creds awarded once), faculty quiz management, directory, search |
| `myapp/tests/test_chat.py` | starting chats, inbox/unread, history paging, access control, real-time delivery/read receipts/presence over the WebSocket, socket authentication, message-id ordering |
| `myapp/tests/test_core.py` | authorization rules, legacy URL redirects, session contents, chat consumer edge cases (duplicates, rate limit, non-members) |

## Browser tests (end-to-end, ~20 seconds)

```bash
pytest                                     # starts its own server, headless Chromium
pytest --headed --slowmo 300               # watch it
```

`e2e/conftest.py` starts Daphne on a free port with `pracitice.settings_e2e`
(fakes + demo data), so these test the real HTTP + WebSocket stack in a real browser:
sign-in per role, no-reload navigation, two-person real-time chat, taking a quiz,
faculty creating a quiz, alumni posting a job, profile rules.

## Demo accounts (fake mode only)

All use the password `Passw0rd!`: `asha.student@example.com`, `bala.student@example.com`
(students), `chitra.alumni@example.com` (alumna), `devi.faculty@example.com` (faculty).
To click around the fake-mode app yourself:

```bash
DJANGO_SETTINGS_MODULE=pracitice.settings_e2e E2E_ORIGIN=http://127.0.0.1:8765 \
  daphne -p 8765 pracitice.asgi:application
```

## CI

`.github/workflows/tests.yml` runs both suites on every push and pull request,
fails if app-test coverage drops below 80%, and uploads screenshots and the server
log when a browser test fails.
