# Deployment reference: Django on Render with GitHub Actions

How **AlumniHub** is deployed, written as a reusable recipe for deploying another
Django app the same way. Copy the templates, replace the `<placeholders>`, and follow
the checklist. Section 9 lists the problems we actually hit and how they were fixed.

---

## 1. The setup at a glance

```
 Developer ── git push ──► GitHub ──► "Tests" workflow (every push / PR)
                              │
                              └─ Actions → "Deploy to Render" → Run workflow (manual)
                                   1. run the test suite (reuses the Tests workflow)
                                   2. POST to the Render deploy hook (secret)
                                   3. poll <APP_URL>/login/ until it answers 200
                                              │
                                              ▼
 Render (free)                                 Render builds the branch set on the service
 ┌─────────────────────────────────────────┐   build:  ./build.sh  (pip install + collectstatic)
 │ Web service  (Python 3.14)              │   start:  daphne -b 0.0.0.0 -p $PORT <project>.asgi:application
 │  Daphne (ASGI: HTTP + WebSockets)       │
 │  WhiteNoise serves /static/             │──► Firebase (Realtime DB, Auth, Storage)
 │  env: SECRET_KEY, DEBUG, REDIS_URL, ... │      via the Admin SDK key in an env secret
 └───────────────┬─────────────────────────┘
                 ▼
 Key Value (free Redis): Channels layer, presence, rate limits
```

| Piece | AlumniHub value | Why |
|---|---|---|
| Host | **Render** free web service + free Key Value | No card needed, supports WebSockets, includes a free Redis |
| App server | **Daphne** (ASGI) | Needed for WebSockets (Django Channels). Use **gunicorn** instead if the app has no WebSockets. |
| Static files | **WhiteNoise** | Daphne/gunicorn don't serve `/static/` |
| Database | **Firebase** (no SQL database) | For an app with a SQL database, see section 8 |
| Config | Environment variables; secrets only in Render/GitHub | Nothing secret in the repo |
| Deploys | **Manual** GitHub Actions workflow, tests first | Render auto-deploy is **off**, so nothing ships without green tests |

Live: `https://alumnihub-9shi.onrender.com` · Branch deployed: `release-1.0`

---

## 2. Files the repo needs

| File | Purpose |
|---|---|
| `requirements.txt` | **Exactly this name** (hosts ignore misnamed files like `requirements.txt.txt`). Pin versions. |
| `build.sh` | Build step on Render (must be executable: `chmod +x build.sh`) |
| `render.yaml` | Render Blueprint: describes the services and env vars |
| `<project>/settings.py` | Reads production config from environment variables |
| `<project>/asgi.py` | Only for WebSockets/Channels |
| `.github/workflows/tests.yml` | Tests on every push; reusable by the deploy workflow |
| `.github/workflows/deploy.yml` | Manual deploy: tests → Render deploy hook → wait until live |
| `.gitignore` | Must ignore key files (`*service-account*.json`, `.env`), `venv/`, `staticfiles/`, local DBs |

---

## 3. Settings for production (`settings.py`)

Defaults keep local development working; Render's environment switches to production.

```python
import os
from django.core.exceptions import ImproperlyConfigured

DEBUG = os.environ.get('DEBUG', 'True').lower() in ('1', 'true', 'yes')

_DEV_SECRET_KEY = 'django-insecure-<local-only>'
SECRET_KEY = os.environ.get('SECRET_KEY', _DEV_SECRET_KEY)
if not DEBUG and SECRET_KEY == _DEV_SECRET_KEY:
    raise ImproperlyConfigured("Set the SECRET_KEY environment variable for production (DEBUG=False).")

# Render sets RENDER_EXTERNAL_HOSTNAME (e.g. myapp-x1y2.onrender.com) automatically
_render_host = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '' if not DEBUG else '*').split(',') if h.strip()]
if _render_host:
    ALLOWED_HOSTS.append(_render_host)
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if h not in ('*', 'localhost', '127.0.0.1')]

# Behind Render's HTTPS proxy
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 60 * 60 * 24 * 30
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',   # right after SecurityMiddleware
    # ... the rest ...
]

STATIC_URL = 'static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
WHITENOISE_USE_FINDERS = DEBUG
if not DEBUG:
    STORAGES = {"staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}
```

Only if the app uses **WebSockets (Channels)**:

```python
INSTALLED_APPS = ['daphne', ...,  'channels', ...]   # 'daphne' FIRST
ASGI_APPLICATION = '<project>.asgi.application'
REDIS_URL = os.environ.get('REDIS_URL', 'redis://127.0.0.1:6379/0')
CHANNEL_LAYERS = {'default': {'BACKEND': 'channels_redis.core.RedisChannelLayer',
                              'CONFIG': {'hosts': [REDIS_URL]}}}
# Origins allowed to open WebSockets (blocks cross-site WebSocket hijacking)
WS_ALLOWED_ORIGINS = ['http://127.0.0.1:8000', 'http://localhost:8000']
if _render_host:
    WS_ALLOWED_ORIGINS.append(f"https://{_render_host}")
```

and in `asgi.py`, wrap the WebSocket router in
`channels.security.websocket.OriginValidator(..., settings.WS_ALLOWED_ORIGINS)`.

Secrets such as a Firebase/Google service-account key: read the **JSON contents** from an env var,
falling back to a local file for development:

```python
raw = os.environ.get('FIREBASE_SERVICE_ACCOUNT_JSON')
cred = credentials.Certificate(json.loads(raw)) if raw else credentials.Certificate('<local-key-file>.json')
```

---

## 4. `build.sh`

```bash
#!/usr/bin/env bash
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
# python manage.py migrate --no-input     # only if the app has a SQL database (section 8)
```

---

## 5. `render.yaml` (Blueprint)

```yaml
services:
  - type: web
    name: <app-name>
    runtime: python
    plan: free
    branch: <branch-to-deploy>             # e.g. main or release-1.0
    buildCommand: ./build.sh
    # WebSockets / Channels:
    startCommand: daphne -b 0.0.0.0 -p $PORT <project>.asgi:application
    # Plain Django (no WebSockets) instead:
    # startCommand: gunicorn <project>.wsgi:application --bind 0.0.0.0:$PORT
    healthCheckPath: /<a-page-that-returns-200>/
    autoDeploy: false                      # deploy only through the GitHub workflow
    envVars:
      - key: PYTHON_VERSION
        value: "3.14"
      - key: DEBUG
        value: "False"
      - key: SECRET_KEY
        generateValue: true                # Render generates a long random key
      - key: REDIS_URL                     # only with Redis
        fromService:
          type: keyvalue
          name: <app-name>-redis
          property: connectionString
      - key: <SOME_SECRET>
        sync: false                        # Render asks for the value in the dashboard

  - type: keyvalue                         # only with Redis
    name: <app-name>-redis
    plan: free
    maxmemoryPolicy: noeviction
    ipAllowList: []                        # reachable only from your Render services
```

---

## 6. GitHub Actions

### `.github/workflows/tests.yml`: runs on every push and is reusable

```yaml
name: Tests
on:
  push:
  pull_request:
  workflow_call:                 # lets deploy.yml reuse it
jobs:
  app-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.14", cache: pip }
      - run: pip install -r requirements.txt     # plus your test tools
      - run: python manage.py test
```

Tests in CI must not need production secrets or services. AlumniHub uses test settings that
swap Firebase and Redis for in-memory fakes; with a SQL DB, Django's test database does this.

### `.github/workflows/deploy.yml`: manual "Run workflow" button

```yaml
name: Deploy to Render
on:
  workflow_dispatch:
    inputs:
      skip-tests:
        description: "Emergency only: deploy without running tests"
        type: boolean
        default: false
concurrency:
  group: deploy-production
  cancel-in-progress: false
jobs:
  tests:
    if: ${{ !inputs.skip-tests }}
    uses: ./.github/workflows/tests.yml
  deploy:
    needs: tests
    if: ${{ always() && (needs.tests.result == 'success' || (inputs.skip-tests && needs.tests.result == 'skipped')) }}
    runs-on: ubuntu-latest
    environment: { name: production, url: "${{ vars.APP_URL }}" }
    steps:
      - name: Trigger the Render deploy
        env: { HOOK: "${{ secrets.RENDER_DEPLOY_HOOK_URL }}" }
        run: |
          [ -n "$HOOK" ] || { echo "::error::Add the RENDER_DEPLOY_HOOK_URL secret"; exit 1; }
          curl --fail --silent --show-error -X POST "$HOOK" -o /dev/null   # never print the hook
      - name: Wait until live
        if: ${{ vars.APP_URL != '' }}
        env: { APP_URL: "${{ vars.APP_URL }}" }
        run: |
          for i in $(seq 1 40); do
            code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 60 "$APP_URL/<health-page>/" || true)
            echo "attempt $i: HTTP $code"; [ "$code" = "200" ] && exit 0; sleep 15
          done
          echo "::warning::Not answering yet; check Render logs."
```

AlumniHub's real files: `.github/workflows/tests.yml` and `.github/workflows/deploy.yml`.

---

## 7. One-time setup checklist

1. **Code:** add the files from sections 2–6, run the tests locally, commit, push.
2. **Put `deploy.yml` on the default branch (`main`).** GitHub only shows the
   "Run workflow" button for workflows that exist on the default branch.
3. **Render → New → Blueprint →** pick the repo and branch. Render shows the services from
   `render.yaml` and asks for every `sync: false` value:
   - paste secrets such as a service-account key as the **whole JSON** (`{` … `}`), no quotes
   - leave optional values empty rather than typing placeholders
4. Wait for the first build (3–5 min). If no deploy starts, click **Manual Deploy → Deploy latest commit**.
5. **Find the real URL** at the top of the web service page. If the name is taken, Render adds
   a suffix (ours is `alumnihub-9shi.onrender.com`).
6. **Render → web service → Settings → Deploy Hook:** copy it (it's a secret).
7. **GitHub → Settings → Secrets and variables → Actions:**
   - Secret `RENDER_DEPLOY_HOOK_URL` = the deploy hook (Secrets tab, **not** Variables)
   - Variable `APP_URL` = `https://<your-app>.onrender.com` (no trailing slash)
8. **Deploy:** Actions → *Deploy to Render* → *Run workflow*.

### After every deploy, verify

```bash
APP=https://<your-app>.onrender.com
curl -s -o /dev/null -w "%{http_code}\n" $APP/<health-page>/            # 200
curl -s -o /dev/null -w "%{redirect_url}\n" http://${APP#https://}/       # → https://...
curl -sI $APP/<health-page>/ | grep -i strict-transport-security          # HSTS present
# WebSockets: expect 101 from your own origin, 403 from another
curl -s --http1.1 -i -N -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
  -H "Origin: $APP" $APP/ws/<path>/ | head -1
```

---

## 8. Adapting to a different app

| If the other app… | Change |
|---|---|
| has **no WebSockets** | gunicorn start command, drop `daphne`/`channels`/Redis/`asgi.py` changes |
| uses a **SQL database** | Render's free Postgres is **deleted after 30 days**. Use a free external Postgres (e.g. Neon), set `DATABASE_URL` as a `sync: false` secret, read it with `dj-database-url`, and add `python manage.py migrate --no-input` to `build.sh`. |
| needs an **admin user** | Render's free tier has no shell: add `python manage.py createsuperuser --no-input \|\| true` to `build.sh` with `DJANGO_SUPERUSER_USERNAME/EMAIL/PASSWORD` secrets |
| stores **uploaded files** | Not on the server disk: it's wiped on every deploy and restart. Use object storage (Firebase Storage, S3, Cloudinary). |
| is **not Django** | The flow is the same (Blueprint, secrets, deploy hook, manual workflow); only the build/start commands and settings differ |

---

## 9. Problems we hit (and the fixes)

| Symptom | Cause | Fix |
|---|---|---|
| Chat didn't work with gunicorn | gunicorn is WSGI only; no WebSockets | Run **Daphne** (ASGI) |
| Pages without CSS/JS in production | Daphne/gunicorn don't serve static files | **WhiteNoise** + `collectstatic` in `build.sh` |
| Sign-in broke after installing Daphne | Daphne pulled in a new pyOpenSSL that the old `oauth2client` (used by pyrebase's DB code) can't use | Use the **Firebase Admin SDK** for DB access; avoid `oauth2client` |
| WebSockets dropped every ~minute | **redis-py 8.x** (pulled in by default) times out inside channels-redis | **Pin `redis==5.2.1`** |
| "Deploy to Render" not listed in Actions | `workflow_dispatch` workflows only show from the **default branch** | Put the workflow file on `main` |
| Deploy job failed: *Add the RENDER_DEPLOY_HOOK_URL secret* | Secret missing, misspelled, or added as a *Variable* | Add it under **Secrets**, exact name |
| Wrong code went live | The deploy hook builds the **branch set on the Render service**, not the branch chosen in the workflow | Keep `branch:` in `render.yaml` / Render settings and the workflow's ref the same |
| 404 at `https://<name>.onrender.com` | Name taken; Render gave the URL a suffix | Copy the real URL from the service page |
| `DisallowedHost` / CSRF failures | Host not in `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` | Use `RENDER_EXTERNAL_HOSTNAME` as in section 3 |
| App refused to start in production | `DEBUG=False` with the dev `SECRET_KEY` (intentional guard) | `generateValue: true` for `SECRET_KEY` |
| First visit takes ~50–60 s | Free instance sleeps after 15 min idle | Accept it, ping it every 10 min (e.g. UptimeRobot), or use a paid instance |

---

## 10. Free-tier limits (Render, at time of writing)

- 750 instance-hours/month per workspace: one service running 24/7 fits; two don't.
- Sleeps after 15 minutes without traffic; wakes in about a minute.
- One free Key Value (Redis) instance per workspace, in memory only (a restart clears it).
- No persistent disk on free instances; local files are wiped on deploys and restarts.
- Free Postgres expires after 30 days.

Check current terms: https://render.com/docs/free
