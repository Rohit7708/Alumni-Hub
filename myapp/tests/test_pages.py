"""Every page for every role: loads, uses the new layout, no user ids in links, and roles are enforced."""
from .base import ALUMNUS, FACULTY, STUDENT, AppTestCase

STUDENT_PAGES = ["/home/", "/home/?period=week", "/home/?leaderboard=all", "/directory/", "/directory/?role=alumni&batch=2019",
                 "/members/19MX050/", "/events/", "/events/?tab=faculty", "/events/evt-alumni-meet/", "/jobs/", "/jobs/?q=zoho",
                 "/jobs/job-zoho-backend/", "/messages/", "/messages/?q=chitra", "/interview-experiences/",
                 "/interview-experiences/?company=Zoho", "/quiz/", "/quiz/1/", "/quiz/1/result/", "/profile/", "/profile/edit/",
                 "/search/?q=zoho"]
ALUMNI_PAGES = ["/alumni/home/", "/alumni/jobs/new/", "/directory/", "/members/21MX101/", "/events/", "/jobs/", "/messages/",
                "/interview-experiences/", "/alumni/quiz/", "/alumni/quiz/1/", "/profile/", "/profile/edit/"]
FACULTY_PAGES = ["/faculty/home/", "/faculty/quizzes/", "/faculty/quizzes/1/", "/faculty/quizzes/1/results/",
                 "/faculty/quizzes/1/results/?batch=2021", "/faculty/quizzes/1/answers/21MX101/", "/faculty/profile/",
                 "/directory/?role=student", "/members/21MX101/", "/events/", "/jobs/", "/jobs/job-zoho-backend/",
                 "/interview-experiences/", "/search/?q=asha"]


class PagesTests(AppTestCase):
    def _check(self, person, pages):
        self.assertEqual(self.login(person).status_code, 302)
        for url in pages:
            self.assertNewPage(self.client.get(url), person, url)

    def test_student_pages(self):
        self._check(STUDENT, STUDENT_PAGES)

    def test_alumni_pages(self):
        self._check(ALUMNUS, ALUMNI_PAGES)

    def test_faculty_pages(self):
        self._check(FACULTY, FACULTY_PAGES)

    def test_each_role_lands_on_its_home(self):
        for person, home in [(STUDENT, "/home/"), (ALUMNUS, "/alumni/home/"), (FACULTY, "/faculty/home/")]:
            self.client.cookies.clear()
            response = self.login(person)
            self.assertRedirects(response, home, fetch_redirect_response=False, msg_prefix=person["email"])
            self.assertRedirects(self.client.get("/"), home, fetch_redirect_response=False)

    def test_role_restrictions(self):
        forbidden = [(STUDENT, ["/alumni/home/", "/alumni/jobs/new/", "/alumni/quiz/", "/faculty/home/", "/faculty/quizzes/"]),
                     (ALUMNUS, ["/faculty/home/", "/faculty/quizzes/1/results/", "/faculty/profile/"]),
                     (FACULTY, ["/home/", "/alumni/home/", "/messages/", "/quiz/", "/profile/edit/"])]
        for person, urls in forbidden:
            self.client.cookies.clear()
            self.login(person)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 403, f"{person['role']} {url}")

    def test_signed_out_users_are_sent_to_login(self):
        for url in ["/home/", "/directory/", "/faculty/home/", "/messages/", "/jobs/job-zoho-backend/"]:
            self.assertRedirects(self.client.get(url), "/login/", fetch_redirect_response=False, msg_prefix=url)

    def test_sidebar_matches_the_role(self):
        self.login(FACULTY)
        html = self.client.get("/faculty/home/").content.decode()
        self.assertNotIn('data-nav="messages"', html)
        self.assertNotIn("chat-client.js", html)          # faculty never open a chat connection
        self.assertIn("Quizzes", html)
        self.client.cookies.clear()
        self.login(STUDENT)
        html = self.client.get("/home/").content.decode()
        self.assertIn('data-nav="messages"', html)
        self.assertIn("chat-client.js", html)

    def test_public_pages(self):
        for url in ["/login/", "/signUp/", "/signUp/?role=alumni", "/signUp/?role=faculty", "/forgot_password/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
