"""Demo accounts and data loaded into the fake Firebase for tests and end-to-end runs.

Every account's password is PASSWORD.
"""
import datetime

from . import fakes

PASSWORD = "Passw0rd!"

STUDENT = {"email": "asha.student@example.com", "uid": "StudentAsha000000000000001", "roll": "21MX101",
           "firstname": "Asha", "lastname": "Kumar", "batch": "2021", "role": "student"}
STUDENT2 = {"email": "bala.student@example.com", "uid": "StudentBala000000000000002", "roll": "22MX201",
            "firstname": "Bala", "lastname": "Raj", "batch": "2022", "role": "student"}
ALUMNUS = {"email": "chitra.alumni@example.com", "uid": "AlumniChitra00000000000003", "roll": "19MX050",
           "firstname": "Chitra", "lastname": "Devi", "batch": "2019", "role": "alumni",
           "workingat": "Zoho", "designation": "Senior Engineer"}
FACULTY = {"email": "devi.faculty@example.com", "uid": "FacultyDevi000000000000004", "username": "Dr. Devi",
           "designation": "Professor", "role": "faculty"}


def _user_details(p):
    return {"role": p["role"], "firstname": p["firstname"], "lastname": p["lastname"], "roll": p["roll"],
            "batch": p["batch"], "department": "MCA", "oemail": p["email"], "pmeail": "", "phone": "9000000000",
            "workingat": p.get("workingat", ""), "designation": p.get("designation", "")}


def load():
    """Reset the fakes and load the demo data."""
    fakes.reset()
    db = fakes.DB
    for p in (STUDENT, STUDENT2, ALUMNUS):
        fakes.AUTH.add_account(p["email"], PASSWORD, uid=p["uid"])
        db.set(f"users/{p['uid']}/details", _user_details(p))
    fakes.AUTH.add_account(FACULTY["email"], PASSWORD, uid=FACULTY["uid"])
    db.set(f"faculty/{FACULTY['uid']}/details", {"role": "faculty", "email": FACULTY["email"], "username": FACULTY["username"],
                                                 "designation": FACULTY["designation"], "workingat": "PSG COLLEGE OF TECHNOLOGY"})

    soon = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
    db.set("event_notification/evt-alumni-meet/details", {
        "id": "evt-alumni-meet", "title": "Alumni Meet", "description": "Annual alumni meet in the main auditorium.",
        "startdate": soon, "enddate": soon, "date": 1_800_000_000.0, "time": "10:00:00",
        "sender_id": FACULTY["uid"], "session_id": FACULTY["uid"], "notification_pushedby": "faculty"})
    for uid in (STUDENT["uid"], STUDENT2["uid"], ALUMNUS["uid"]):
        db.set(f"view_status/{uid}/notification/evt-alumni-meet/status", {"isopen": False})

    db.set("interview_posts/job-zoho-backend", {
        "post_id": "job-zoho-backend", "company_name": "Zoho", "profile": "Backend Engineer",
        "description": "Referral available for 2026 graduates.", "rounds": "3", "interview_date": soon, "last_date": soon,
        "posted_by": ALUMNUS["uid"], "sender_name": "Chitra Devi", "sender_rollnumber": ALUMNUS["roll"],
        "posted_at": "2026-01-01T00:00:00+00:00"})

    db.set("quiz/counters", {"category": 1, "question": 3})
    db.set("quiz/categories/c1", {"id": 1, "title": "Java", "detail": "Java", "image_path": None, "image_name": None})
    questions = [("Extension of Java source files?", ".java", ".class", ".js", ".py", ".java"),
                 ("Keyword to inherit a class?", "implements", "extends", "inherits", "super", "extends"),
                 ("Which is not a Java feature?", "Portable", "Object oriented", "Use of pointers", "Robust", "Use of pointers")]
    for i, (q, a, b, c, d, right) in enumerate(questions, start=1):
        db.set(f"quiz/questions/c1/q{i}", {"id": i, "category_id": 1, "question": q, "opt_1": a, "opt_2": b,
                                            "opt_3": c, "opt_4": d, "right_opt": right})

    db.set("Interview_Exp/exp-zoho/details", {"name": "Chitra Devi", "company": "Zoho", "exp": "Two coding rounds and a design round.",
                                              "roll": ALUMNUS["roll"], "role": "alumni", "posted_at": "2026-01-01T00:00:00+00:00"})
