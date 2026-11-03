"""End-to-end flows through the real views (with the in-memory Firebase)."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile

from myapp.testing import fakes

from .base import ALUMNUS, FACULTY, STUDENT, STUDENT2, AppTestCase


class SignInTests(AppTestCase):
    def test_wrong_password_shows_an_error(self):
        response = self.login(STUDENT, password="wrong")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid Credentials")
        self.assertRedirects(self.client.get("/home/"), "/login/", fetch_redirect_response=False)

    def test_session_lives_server_side_and_logout_ends_it(self):
        self.login(STUDENT)
        sessions = self.db.get("sessions") or {}
        self.assertEqual(len(sessions), 1)
        self.assertNotIn("fake-refresh", str(sessions))       # no Firebase tokens stored
        self.assertEqual(self.client.get("/home/").status_code, 200)
        self.client.get("/logout/")
        self.assertRedirects(self.client.get("/home/"), "/login/", fetch_redirect_response=False)

    def test_disabled_account_is_signed_out_at_the_next_recheck(self):
        self.login(STUDENT)
        fakes.AUTH.accounts[STUDENT["email"]]["disabled"] = True
        key = next(iter(self.db.get("sessions")))
        session = self.client.session
        session["account_checked_at"] = 0       # pretend the 30-minute re-check is due
        session.save()
        self.assertRedirects(self.client.get("/home/"), "/login/", fetch_redirect_response=False)

    def test_account_without_profile_is_refused(self):
        fakes.AUTH.add_account("ghost@example.com", "Passw0rd!")
        response = self.client.post("/postsignIn/", {"email": "ghost@example.com", "password": "Passw0rd!"})
        self.assertContains(response, "no profile yet")

    def test_forgot_password_never_reveals_whether_an_account_exists(self):
        for email in [STUDENT["email"], "nobody@example.com"]:
            response = self.client.post("/forgot_password/", {"email": email})
            self.assertContains(response, "Check your email")
        self.assertEqual(fakes.AUTH.reset_emails, [STUDENT["email"], "nobody@example.com"])


class SignUpTests(AppTestCase):
    def _signup(self, **fields):
        data = {"role": "student", "firstname": "Nila", "lastname": "S", "oemail": "nila@example.com", "roll_number": "23MX301",
                "phone": "9111111111", "department": "MCA", "batch": "2023", "password1": "Passw0rd!", "agree": "on"}
        data.update(fields)
        return self.client.post("/postsignUp/", data)

    def test_student_signup_creates_profile_and_can_sign_in(self):
        self.assertContains(self._signup(), "successfully created")
        uid = fakes.AUTH.accounts["nila@example.com"]["uid"]
        self.assertEqual(self.db.get(f"users/{uid}/details/role"), "student")
        self.assertEqual(self.client.post("/postsignIn/", {"email": "nila@example.com", "password": "Passw0rd!"}).status_code, 302)

    def test_alumni_and_faculty_signup(self):
        self._signup(role="alumni", oemail="old@example.com", roll_number="18MX010")
        self.assertEqual(self.db.get(f"users/{fakes.AUTH.accounts['old@example.com']['uid']}/details/role"), "alumni")
        self._signup(role="faculty", oemail="prof@example.com", designation="Lecturer")
        self.assertEqual(self.db.get(f"faculty/{fakes.AUTH.accounts['prof@example.com']['uid']}/details/designation"), "Lecturer")

    def test_signup_errors(self):
        self.assertContains(self._signup(oemail=STUDENT["email"]), "already exists")
        self.assertContains(self._signup(oemail="weak@example.com", password1="123"), "too weak")
        self.assertContains(self._signup(oemail="mismatch@example.com", password2="different"), "does not Match")

    def test_a_role_cannot_be_invented(self):
        self._signup(role="admin", oemail="sneaky@example.com")
        self.assertEqual(self.db.get(f"users/{fakes.AUTH.accounts['sneaky@example.com']['uid']}/details/role"), "student")


class ProfileTests(AppTestCase):
    def _save(self, **fields):
        data = {"firstname": "Asha", "lastname": "Kumar", "phone": "9000000000", "batch": "2021", "department": "MCA", "pmeail": ""}
        data.update(fields)
        return self.client.post("/profile/edit/", data)

    def test_student_cannot_change_roll_role_or_work_details(self):
        self.login(STUDENT)
        self.assertContains(self._save(roll="HACK", role="alumni", workingat="HackCorp", designation="CEO", phone="9999999999"), "Profile saved")
        d = self.db.get(f"users/{STUDENT['uid']}/details")
        self.assertEqual((d["roll"], d["role"], d["workingat"], d["designation"], d["phone"]), ("21MX101", "student", "", "", "9999999999"))
        self.assertNotContains(self.client.get("/profile/edit/"), 'name="workingat"')

    def test_alumni_can_set_work_details(self):
        self.login(ALUMNUS)
        self.assertContains(self.client.get("/profile/edit/"), 'name="workingat"')
        self._save(firstname="Chitra", lastname="Devi", batch="2019", workingat="Freshworks", designation="Lead")
        d = self.db.get(f"users/{ALUMNUS['uid']}/details")
        self.assertEqual((d["workingat"], d["designation"], d["role"]), ("Freshworks", "Lead", "alumni"))

    def test_photo_upload_is_validated_and_stored(self):
        self.login(STUDENT)
        bad = SimpleUploadedFile("x.exe", b"MZ", content_type="application/octet-stream")
        self.assertContains(self._save(userimage=bad), "file type")
        photo = SimpleUploadedFile("me.png", b"\x89PNG fake", content_type="image/png")
        self.assertContains(self._save(userimage=photo), "Profile saved")
        record = self.db.get(f"user_images/{STUDENT['uid']}")
        self.assertEqual(record["name"], "me.png")
        self.assertIn(record["path"], fakes.BUCKET.files)

    def test_faculty_profile(self):
        self.login(FACULTY)
        response = self.client.post("/faculty/profile/", {"username": "Dr. Devi R", "designation": "HOD", "workingat": "PSG", "email": "x@evil.com"})
        self.assertContains(response, "Profile saved")
        d = self.db.get(f"faculty/{FACULTY['uid']}/details")
        self.assertEqual((d["username"], d["designation"], d["email"]), ("Dr. Devi R", "HOD", FACULTY["email"]))


class EventsAndJobsTests(AppTestCase):
    def test_post_event_marks_it_unseen_for_others(self):
        self.login(STUDENT)
        response = self.client.post("/events/", {"title": "Hackathon", "des": "48h", "startdate": "2030-01-10", "enddate": "2030-01-11"})
        self.assertRedirects(response, "/events/?tab=mine&posted=1", fetch_redirect_response=False)
        events = {e["details"]["title"]: (k, e["details"]) for k, e in self.db.get("event_notification").items()}
        key, event = events["Hackathon"]
        self.assertEqual(event["notification_pushedby"], "student")
        self.assertFalse(self.db.get(f"view_status/{ALUMNUS['uid']}/notification/{key}/status/isopen"))
        self.assertIsNone(self.db.get(f"view_status/{STUDENT['uid']}/notification/{key}"))   # not for the poster

    def test_event_validation(self):
        self.login(STUDENT)
        self.assertContains(self.client.post("/events/", {"title": "X", "startdate": "2030-01-10", "enddate": "2030-01-01"}), "before the start date")
        self.assertContains(self.client.post("/events/", {"title": "", "startdate": ""}), "required")

    def test_opening_an_event_marks_it_seen(self):
        self.login(STUDENT)
        self.assertContains(self.client.get("/events/"), "chip-new")
        self.client.get("/events/evt-alumni-meet/")
        self.assertTrue(self.db.get(f"view_status/{STUDENT['uid']}/notification/evt-alumni-meet/status/isopen"))

    def test_alumni_post_a_job_and_students_see_it_as_new(self):
        self.login(ALUMNUS)
        response = self.client.post("/alumni/jobs/new/", {"company_name": "Freshworks", "profile": "Data Analyst",
                                                          "description": "Referral", "rounds": "2", "interview_date": "2030-02-01"})
        post_id = next(k for k, v in self.db.get("interview_posts").items() if v["company_name"] == "Freshworks")
        self.assertRedirects(response, f"/jobs/{post_id}/", fetch_redirect_response=False)
        self.client.cookies.clear()
        self.login(STUDENT)
        self.assertContains(self.client.get("/jobs/"), "Data Analyst")
        self.assertFalse(self.db.get(f"view_interview_post_status/{STUDENT['uid']}/notification/{post_id}/status/isopen"))
        self.client.get(f"/jobs/{post_id}/")
        self.assertTrue(self.db.get(f"view_interview_post_status/{STUDENT['uid']}/notification/{post_id}/status/isopen"))

    def test_job_post_validation(self):
        self.login(ALUMNUS)
        self.assertContains(self.client.post("/alumni/jobs/new/", {"company_name": "", "profile": ""}), "required")


class InterviewExperienceTests(AppTestCase):
    def test_share_uses_your_profile_name_and_roll(self):
        self.login(STUDENT)
        self.client.post("/interview-experiences/", {"company": "Infosys", "exp": "Aptitude then HR.", "name": "Fake Name"})
        exp = next(v["details"] for v in self.db.get("Interview_Exp").values() if v["details"]["company"] == "Infosys")
        self.assertEqual((exp["name"], exp["roll"]), ("Asha Kumar", "21MX101"))
        self.assertContains(self.client.get("/interview-experiences/?company=Infosys"), "Aptitude then HR.")

    def test_faculty_can_read_but_not_post(self):
        self.login(FACULTY)
        self.assertContains(self.client.get("/interview-experiences/"), "Two coding rounds")
        self.client.post("/interview-experiences/", {"company": "Nope", "exp": "x"})
        self.assertFalse(any(v["details"]["company"] == "Nope" for v in self.db.get("Interview_Exp").values()))


class QuizTests(AppTestCase):
    def _answer_all(self, answers):
        for qid, answer in answers:
            self.client.get("/quiz/1/")
            self.client.post(f"/quiz/1/answer/{qid}/", {"answer": answer})

    def test_take_quiz_earn_creds_once(self):
        self.login(STUDENT)
        self._answer_all([(1, ".java"), (2, "extends"), (3, "Robust")])        # 2 of 3 right
        self.assertRedirects(self.client.get("/quiz/1/"), "/quiz/1/result/", fetch_redirect_response=False)
        self.assertEqual(self.db.get(f"points/{STUDENT['uid']}/point"), 2)
        for _ in range(3):                                                      # replaying the last answer
            self.client.post("/quiz/1/answer/3/", {"answer": "Use of pointers"})
            self.client.get("/quiz/1/")
        self.assertEqual(self.db.get(f"points/{STUDENT['uid']}/point"), 2)
        self.assertContains(self.client.get("/quiz/1/result/"), "2/3")
        home = self.client.get("/home/").content.decode()
        self.assertIn('stat-value">2<', home)       # creds
        self.assertIn('stat-value">#1<', home)      # rank

    def test_answers_must_be_one_of_the_options(self):
        self.login(STUDENT)
        self.client.get("/quiz/1/")
        self.client.post("/quiz/1/answer/1/", {"answer": "<script>"})
        answers = list(self.db.get(f"quiz/answers/{STUDENT['uid']}/c1").values())
        self.assertEqual(answers[0]["right_answer"], "Not Submitted")

    def test_faculty_create_quiz_and_follow_results(self):
        self.login(FACULTY)
        bad = self.client.post("/faculty/quizzes/", {"title": "SQL", "question_0": "Q?", "opt1_0": "A", "opt2_0": "B"})
        self.assertContains(bad, "Pick the correct answer")
        response = self.client.post("/faculty/quizzes/", {
            "title": "SQL", "question_0": "SELECT gets rows?", "opt1_0": "Yes", "opt2_0": "No", "correct_0": "1",
            "question_1": "", "opt1_1": "", "question_2": "JOIN combines?", "opt1_2": "Tables", "opt2_2": "Files", "correct_2": "1"})
        category = next(c for c in self.db.get("quiz/categories").values() if c["title"] == "SQL")
        self.assertRedirects(response, f"/faculty/quizzes/{category['id']}/?created=1", fetch_redirect_response=False)
        self.assertEqual(len(self.db.get(f"quiz/questions/c{category['id']}")), 2)   # the empty row was skipped

        self.client.cookies.clear()
        self.login(STUDENT)
        self._answer_all([(1, ".java"), (2, "extends"), (3, "Use of pointers")])
        self.client.get("/quiz/1/")
        self.client.cookies.clear()
        self.login(FACULTY)
        results = self.client.get("/faculty/quizzes/1/results/").content.decode()
        self.assertIn("Completed · 3 correct", results)
        self.assertContains(self.client.get("/faculty/quizzes/1/answers/21MX101/"), "3/3")


class DirectoryAndSearchTests(AppTestCase):
    def test_directory_lists_you_first_and_filters(self):
        self.login(STUDENT2)
        html = self.client.get("/directory/").content.decode()
        self.assertLess(html.index("Bala Raj"), html.index("Chitra Devi"))
        html = self.client.get("/directory/?role=alumni").content.decode()
        self.assertIn("Chitra Devi", html)
        self.assertNotIn("Asha Kumar", html)

    def test_contact_details_only_for_faculty(self):
        self.login(STUDENT2)
        self.assertNotContains(self.client.get("/members/21MX101/"), "asha.student@example.com")
        self.client.cookies.clear()
        self.login(FACULTY)
        self.assertContains(self.client.get("/members/21MX101/"), "asha.student@example.com")

    def test_search_people_jobs_events(self):
        self.login(STUDENT)
        html = self.client.get("/search/?q=zoho").content.decode()
        self.assertIn("Chitra Devi", html)          # alumna working at Zoho
        self.assertIn("Backend Engineer", html)     # Zoho job
        self.assertNotIn("9000000000", html)        # never phone numbers in search
