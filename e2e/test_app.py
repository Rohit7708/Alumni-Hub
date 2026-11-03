"""User journeys in a real browser, against the real app (fake Firebase + demo data)."""
import re

from playwright.sync_api import expect

from conftest import ALUMNUS, FACULTY, STUDENT, STUDENT2


def test_sign_in_each_role_and_sign_out(new_page, sign_in):
    for person, home, heading in [(STUDENT, "/home/", "Welcome back, Asha"), (ALUMNUS, "/alumni/home/", "Welcome back, Chitra"),
                                  (FACULTY, "/faculty/home/", "Welcome back, Dr. Devi")]:
        page = sign_in(new_page(), person)
        assert page.url.endswith(home)
        expect(page.locator("h1").first).to_have_text(heading)
        page.click(".nav-bottom a:has-text('Log out')")
        page.wait_for_url(re.compile(r"/login/"))
        page.goto("/home/")
        expect(page).to_have_url(re.compile(r"/login/"))


def test_wrong_password_is_rejected(new_page, server):
    page = new_page()
    page.goto("/login/")
    page.fill("#email", STUDENT["email"])
    page.fill("#password", "not-the-password")
    page.click("button[type=submit]")
    expect(page.locator(".alert")).to_contain_text("Invalid Credentials")


def test_sidebar_navigation_never_reloads_the_page(new_page, sign_in):
    page = sign_in(new_page(), STUDENT)
    page.evaluate("window.__stillHere = true")
    for label, path, title in [("Directory", "/directory/", "Directory"), ("News & Events", "/events/", "News & Events"),
                               ("Jobs", "/jobs/", "Jobs"), ("Messages", "/messages/", "Messages"),
                               ("Interview Experiences", "/interview-experiences/", "Interview Experiences"),
                               ("Quiz", "/quiz/", "Quiz")]:
        page.click(f".sidebar .nav a:has-text('{label}')")
        page.wait_for_url(re.compile(re.escape(path) + "$"))
        expect(page.locator(".page-title")).to_have_text(title)
        expect(page.locator(".sidebar .nav a.active")).to_contain_text(label)
    page.go_back()
    page.wait_for_url(re.compile(r"/interview-experiences/$"))
    assert page.evaluate("window.__stillHere") is True, "a sidebar click reloaded the whole page"
    assert page.js_errors == []


def test_real_time_chat_between_two_people(new_page, sign_in):
    asha = sign_in(new_page(), STUDENT)
    chitra = sign_in(new_page(), ALUMNUS)
    asha.goto("/messages/with/19MX050/")                      # Asha opens a chat with Chitra (alumna)
    asha.wait_for_url(re.compile(r"/messages/c_"))
    chat_url = asha.url
    asha.wait_for_function("window.AlumniChat && AlumniChat.isOpen()")

    asha.fill("#message", "Hello Chitra! <b>bold?</b>")
    asha.press("#message", "Enter")
    expect(asha.locator(".row.me .ticks").last).to_have_text("✓")          # saved by the server

    chitra.goto("/messages/")
    expect(chitra.locator("#inbox .preview-text").first).to_contain_text("Hello Chitra!")
    chitra.click("#inbox .convo")
    chitra.wait_for_url(chat_url)
    expect(chitra.locator(".row.them .bubble").first).to_contain_text("Hello Chitra! <b>bold?</b>")   # shown as text
    expect(asha.locator(".row.me .ticks").last).to_have_text("✓✓")          # Asha sees it was read

    chitra.wait_for_function("AlumniChat.isOpen()")
    chitra.type("#message", "Hi Asha", delay=60)
    expect(asha.locator("#partner-status")).to_have_text("typing…")
    chitra.press("#message", "Enter")
    expect(asha.locator(".row.them .bubble").last).to_contain_text("Hi Asha")   # arrives without reloading
    assert asha.js_errors == [] and chitra.js_errors == []


def test_take_a_quiz_and_see_creds(new_page, sign_in):
    page = sign_in(new_page(), STUDENT2)
    page.goto("/quiz/")
    page.click(".quiz:has-text('Java') a:has-text('Take quiz')")
    for answer in [".java", "extends", "Use of pointers"]:
        expect(page.locator(".q-text")).to_be_visible()
        page.check(f"input[name=answer][value='{answer}']")
        page.click(".actions button[type=submit]:not([name=skip])")
    page.wait_for_url(re.compile(r"/quiz/1/result/"))
    expect(page.locator(".stat-value").first).to_have_text("3/3")
    page.click(".sidebar .nav a:has-text('Home')")
    expect(page.locator(".stat-value").first).to_have_text("3")             # creds on the dashboard


def test_faculty_create_a_quiz(new_page, sign_in):
    page = sign_in(new_page(), FACULTY)
    page.click(".sidebar .nav a:has-text('Quizzes')")
    page.fill("#title", "Networks basics")
    q = page.locator("#questions .q").nth(0)
    q.locator(".q-text").fill("Port of HTTPS?")
    q.locator(".opt .input").nth(0).fill("443")
    q.locator(".opt .input").nth(1).fill("80")
    q.locator(".opt input[type=radio]").nth(0).check()
    page.click("#add-question")
    q2 = page.locator("#questions .q").nth(1)
    q2.locator(".q-text").fill("OSI layers?")
    q2.locator(".opt .input").nth(0).fill("5")
    q2.locator(".opt .input").nth(1).fill("7")
    q2.locator(".opt input[type=radio]").nth(1).check()
    page.click("button:has-text('Create quiz')")
    page.wait_for_url(re.compile(r"/faculty/quizzes/\d+/\?created=1"))
    expect(page.locator(".page-title")).to_have_text("Networks basics")
    expect(page.locator(".q")).to_have_count(2)
    expect(page.locator(".opt.right")).to_have_text(["443Correct", "7Correct"])


def test_alumni_post_a_job_students_get_it(new_page, sign_in):
    alumna = sign_in(new_page(), ALUMNUS)
    alumna.click(".sidebar .nav a:has-text('Jobs')")
    alumna.click("a:has-text('Post a job')")
    alumna.fill("#company_name", "Freshworks")
    alumna.fill("#profile", "Data Analyst")
    alumna.fill("#description", "Referral available.")
    alumna.click("button:has-text('Post job')")
    alumna.wait_for_url(re.compile(r"/jobs/[0-9a-f-]{36}/"))
    expect(alumna.locator("h1.title")).to_have_text("Data Analyst")

    student = sign_in(new_page(), STUDENT)
    student.click(".sidebar .nav a:has-text('Jobs')")
    card = student.locator(".job:has-text('Data Analyst')")
    expect(card.locator(".chip-new")).to_be_visible()
    card.click()
    expect(student.locator(".company")).to_contain_text("Referred by Chitra Devi")


def test_profile_work_details_are_for_alumni_only(new_page, sign_in):
    student = sign_in(new_page(), STUDENT)
    student.click(".nav-bottom a:has-text('My profile')")
    student.click("a:has-text('Edit profile')")
    expect(student.locator("#workingat")).to_have_count(0)
    expect(student.locator("#roll")).to_have_attribute("readonly", "")

    alumna = sign_in(new_page(), ALUMNUS)
    alumna.goto("/profile/edit/")
    alumna.fill("#workingat", "Freshworks")
    alumna.click("button:has-text('Save profile')")
    expect(alumna.locator(".alert-ok")).to_have_text("Profile saved.")
    alumna.goto("/members/19MX050/")
    expect(alumna.locator(".profile-role")).to_contain_text("Freshworks")
