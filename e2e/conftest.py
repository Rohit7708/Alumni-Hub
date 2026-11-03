"""Browser tests: start the real app on Daphne against the in-memory fakes, then drive Chromium.

    pip install -r requirements-dev.txt && python -m playwright install chromium
    pytest                      # headless
    pytest --headed --slowmo 300   # watch it run
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from myapp.testing.seed import ALUMNUS, FACULTY, PASSWORD, STUDENT, STUDENT2  # noqa: E402,F401


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def server():
    port = int(os.environ.get("E2E_PORT") or _free_port())
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "pracitice.settings_e2e", "E2E_ORIGIN": base, "PYTHONUNBUFFERED": "1"}
    log = open(ROOT / "e2e" / "server.log", "w")
    proc = subprocess.Popen([sys.executable, "-m", "daphne", "-b", "127.0.0.1", "-p", str(port), "pracitice.asgi:application"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    deadline = time.time() + 40
    while time.time() < deadline:
        try:
            if urllib.request.urlopen(base + "/login/", timeout=2).status == 200:
                break
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError(f"Server exited early; see {ROOT / 'e2e' / 'server.log'}")
            time.sleep(0.3)
    else:
        proc.terminate()
        raise RuntimeError(f"Server didn't start; see {ROOT / 'e2e' / 'server.log'}")
    yield base
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


@pytest.fixture
def sign_in(server):
    """sign_in(page, person) -> lands on the person's home page."""
    def _sign_in(page, person):
        page.goto(server + "/login/")
        page.fill("#email", person["email"])
        page.fill("#password", PASSWORD)
        with page.expect_navigation(url=lambda url: "/home/" in url):
            page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")
        return page
    return _sign_in


@pytest.fixture
def new_page(browser, server):
    """A fresh, isolated browser context per call (two of them = two different users)."""
    contexts = []

    def _new_page():
        ctx = browser.new_context(viewport={"width": 1366, "height": 850}, base_url=server)
        contexts.append(ctx)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.js_errors = errors
        return page
    yield _new_page
    for ctx in contexts:
        ctx.close()
