"""Shared helpers: every test starts from fresh demo data in the in-memory Firebase."""
import re

from django.test import SimpleTestCase

from myapp.testing import fakes, seed

STUDENT, STUDENT2, ALUMNUS, FACULTY = seed.STUDENT, seed.STUDENT2, seed.ALUMNUS, seed.FACULTY


class AppTestCase(SimpleTestCase):
    def setUp(self):
        seed.load()
        self.db = fakes.DB

    def login(self, person, password=seed.PASSWORD):
        return self.client.post("/postsignIn/", {"email": person["email"], "password": password})

    def assertNewPage(self, response, user=None, msg=""):
        """200, rendered with the shared new layout, and no user id in any link."""
        self.assertEqual(response.status_code, 200, msg)
        html = response.content.decode()
        self.assertIn("data-app-shell", html, f"{msg}: not the new layout")
        if user:
            links = re.findall(r'(?:href|action|src)="([^"]*)"', html)
            self.assertEqual([l for l in links if user["uid"] in l], [], f"{msg}: user id in a URL")
        return html
