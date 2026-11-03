"""Data for the member screens: directory, profiles, events, jobs, messages,
interview experiences and quizzes.

Each function loads a Realtime Database node once and works on it in Python,
instead of one request per item. Only directory-level fields of other people
are exposed (no emails or phone numbers); contact goes through Messages.
"""
import datetime
import uuid

from firebase_admin import db

from . import firebase  # noqa: F401  initializes the Firebase Admin SDK
from . import store
from .dashboard import _date_range, initials

def _get(path):
    return db.reference(path).get()


def _clean(value, max_length=200):
    return (value or "").strip()[:max_length]


# ---------- People ----------

def all_users():
    return {uid: (rec or {}).get("details") or {} for uid, rec in (_get("users") or {}).items()}


def _photos():
    return {uid: store.StoredFile(rec.get("path"), rec.get("name"))
            for uid, rec in (_get("user_images") or {}).items() if rec}


def public_profile(u, photo=None):
    is_alumni = u.get("role") == "alumni"   # work details are shown for alumni only
    return {
        "name": f"{u.get('firstname', '')} {u.get('lastname', '')}".strip() or "Member",
        "initials": initials(u.get("firstname"), u.get("lastname")),
        "role": (u.get("role") or "").capitalize(),
        "roll": u.get("roll", ""),
        "department": u.get("department", ""),
        "batch": u.get("batch", ""),
        "workingat": u.get("workingat", "") if is_alumni else "",
        "designation": u.get("designation", "") if is_alumni else "",
        "photo": photo.url if photo else "",
    }


def directory(q="", role="", batch="", department="", limit=60, me=None):
    users = all_users()
    photos = _photos()
    q = q.strip().lower()
    rows = []
    for uid, u in users.items():
        if role and u.get("role") != role:
            continue
        if batch and str(u.get("batch")) != batch:
            continue
        if department and u.get("department") != department:
            continue
        work = ("workingat", "designation") if u.get("role") == "alumni" else ()
        text = " ".join(str(u.get(k) or "") for k in ("firstname", "lastname", "roll", *work)).lower()
        if q and q not in text:
            continue
        rows.append({**public_profile(u, photos.get(uid)), "is_me": uid == me})
    # You first (when you match the filters), then alumni, then students, each by name
    rows.sort(key=lambda r: (not r["is_me"], r["role"] != "Alumni", r["name"].lower()))
    return {
        "people": rows[:limit],
        "total": len(rows),
        "limited": len(rows) > limit,
        "batches": sorted({str(u.get("batch")) for u in users.values() if u.get("batch")}, reverse=True),
        "departments": sorted({u.get("department") for u in users.values() if u.get("department")}),
    }


def find_by_roll(roll):
    """(uid, details) of the member with this roll number, or (None, None)."""
    if not roll:
        return None, None
    for uid, u in all_users().items():
        if u.get("roll") == roll:
            return uid, u
    return None, None


# ---------- Events ----------

def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _event(e, unseen):
    start = e.get("startdate") or ""
    try:
        day = datetime.date.fromisoformat(start)
        month, day_num = day.strftime("%b").upper(), day.strftime("%d")
    except ValueError:
        month, day_num = "", ""
    return {
        "id": e.get("id", ""),
        "title": e.get("title") or "Event",
        "description": e.get("description") or "",
        "startdate": start,
        "enddate": e.get("enddate") or "",
        "when": _date_range(start, e.get("enddate") or ""),
        "month": month,
        "day": day_num,
        "source": (e.get("notification_pushedby") or "").capitalize(),
        "posted": _as_float(e.get("date")),
        "unseen": unseen,
        "mine": False,
    }


def events(session_id, tab="all"):
    status = {k: ((v or {}).get("status") or {}).get("isopen", True)
              for k, v in (_get(f"view_status/{session_id}/notification") or {}).items()}
    items, unseen_by_source = [], {"faculty": 0, "alumni": 0, "student": 0}
    for key, rec in (_get("event_notification") or {}).items():
        e = (rec or {}).get("details") or {}
        e.setdefault("id", key)
        item = _event(e, unseen=status.get(key) is False)
        item["mine"] = session_id in (e.get("sender_id"), e.get("session_id"))
        source = (e.get("notification_pushedby") or "").lower()
        if item["unseen"] and source in unseen_by_source:
            unseen_by_source[source] += 1
        if tab == "mine" and not item["mine"]:
            continue
        if tab in unseen_by_source and source != tab:
            continue
        items.append(item)
    items.sort(key=lambda i: i["posted"], reverse=True)
    return {"events": items, "unseen": unseen_by_source, "tab": tab}


def event(session_id, event_id):
    key = store._key(event_id)
    e = (_get(f"event_notification/{key}/details") if key else None)
    if not e:
        return None
    e.setdefault("id", key)
    db.reference(f"view_status/{session_id}/notification/{key}/status").update({"isopen": True})
    item = _event(e, unseen=False)
    item["attachment"] = store.get_attachment(key)
    return item


def post_event(session_id, role, title, description, startdate, enddate, attachment=None):
    """Create an event visible to everyone. Returns (event_id, error)."""
    title, description = _clean(title, 150), _clean(description, 4000)
    if not title or not startdate:
        return None, "Title and start date are required."
    try:
        start = datetime.date.fromisoformat(startdate)
        end = datetime.date.fromisoformat(enddate) if enddate else start
    except ValueError:
        return None, "Please enter valid dates."
    if end < start:
        return None, "End date can't be before the start date."
    if attachment:
        error = store.validate_upload(attachment, store.DOCUMENT_TYPES, 10)
        if error:
            return None, error

    event_id = str(uuid.uuid4())
    now = datetime.datetime.now(datetime.timezone.utc)
    db.reference(f"event_notification/{event_id}/details").set({
        "id": event_id, "title": title, "description": description,
        "startdate": start.isoformat(), "enddate": end.isoformat(),
        "time": now.strftime("%H:%M:%S"), "date": now.timestamp(),
        "sender_id": session_id, "session_id": session_id, "notification_pushedby": role,
    })
    # Mark it unseen for every member and faculty in one write
    everyone = list((_get("users") or {}).keys()) + list((_get("faculty") or {}).keys())
    db.reference().update({f"view_status/{uid}/notification/{event_id}/status": {"isopen": False}
                           for uid in everyone if uid != session_id})
    if attachment:
        try:
            store.add_attachment(event_id, attachment)
        except Exception:
            return event_id, "Event posted, but the attachment could not be uploaded."
    return event_id, None


# ---------- Jobs ----------

def _job(post_id, j, unseen):
    return {
        "id": post_id,
        "role": j.get("profile") or "Job opening",
        "company": j.get("company_name") or "",
        "description": j.get("description") or "",
        "rounds": j.get("rounds") or "",
        "interview_date": j.get("interview_date") or "",
        "last_date": j.get("last_date") or "",
        "posted_by": j.get("sender_name") or "",
        "posted_by_roll": j.get("sender_rollnumber") or "",
        "posted_at": j.get("posted_at") or "",
        "unseen": unseen,
    }


def jobs(session_id, q=""):
    status = {k: ((v or {}).get("status") or {}).get("isopen", True)
              for k, v in (_get(f"view_interview_post_status/{session_id}/notification") or {}).items()}
    q = q.strip().lower()
    items = []
    for post_id, j in (_get("interview_posts") or {}).items():
        if not j:
            continue
        item = _job(j.get("post_id") or post_id, j, unseen=status.get(post_id) is False)
        if q and q not in f"{item['role']} {item['company']} {item['description']}".lower():
            continue
        items.append(item)
    items.sort(key=lambda i: (i["posted_at"], i["interview_date"]), reverse=True)
    return items


def job(session_id, post_id):
    key = store._key(post_id)
    j = _get(f"interview_posts/{key}") if key else None
    if not j:
        return None
    db.reference(f"view_interview_post_status/{session_id}/notification/{key}/status").update({"isopen": True})
    item = _job(key, j, unseen=False)
    item["attachment"] = store.get_attachment(key)
    return item


# ---------- Interview experiences ----------

def interview_experiences(company=""):
    items = []
    # Students wrote to Interview_Exp/<id>/details, alumni to Interview_exp/<id>
    for key, rec in (_get("Interview_Exp") or {}).items():
        items.append(((rec or {}).get("details") or {}, key))
    for key, rec in (_get("Interview_exp") or {}).items():
        items.append(((rec or {}).get("details") or rec or {}, key))
    experiences, companies = [], {}
    for e, key in items:
        name = (e.get("company") or "").strip()
        if not name:
            continue
        companies.setdefault(name.lower(), name)
        if company and name.lower() != company.lower():
            continue
        experiences.append({"id": key, "company": name, "name": e.get("name") or "",
                            "rounds": e.get("rounds") or "", "exp": e.get("exp") or "",
                            "roll": e.get("roll") or "", "role": (e.get("role") or "").capitalize(),
                            "posted_at": e.get("posted_at") or ""})
    experiences.sort(key=lambda e: e["posted_at"], reverse=True)
    return {"experiences": experiences, "companies": sorted(companies.values(), key=str.lower)}


def share_interview_experience(details, role, company, exp):
    company, exp = _clean(company, 120), _clean(exp, 6000)
    if not company or not exp:
        return "Company and your experience are required."
    db.reference(f"Interview_Exp/{uuid.uuid4()}/details").set({
        "name": f"{details.get('firstname', '')} {details.get('lastname', '')}".strip(),
        "company": company, "exp": exp, "roll": details.get("roll", ""),
        "role": role, "posted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    return None


# ---------- Quiz ----------

def quiz_list(user):
    completed = store.completed_quizzes(user)
    items = []
    for c in store.categories():
        questions = store.questions(c.id)
        answered = store.answered_question_ids(user, c.id) if c.id not in completed else set()
        items.append({"category": c, "questions": len(questions),
                      "completed": c.id in completed, "score": (completed.get(c.id) or {}).get("score"),
                      "in_progress": bool(answered) and c.id not in completed})
    return items


def next_unanswered(user, category_id):
    questions = store.questions(category_id)
    answered = store.answered_question_ids(user, category_id)
    remaining = [q for q in questions if q.id not in answered]
    position = len(questions) - len(remaining) + 1
    return (remaining[0] if remaining else None), position, len(questions)


def quiz_score(user, category_id):
    rows = store.answers(user, category_id)
    skipped = sum(1 for r in rows if r.right_answer == "Not Submitted")
    right = sum(1 for r in rows if r.question.right_opt == r.right_answer)
    return {"rows": rows, "skipped": skipped, "attempted": len(rows) - skipped, "right": right, "total": len(rows)}


def award_quiz_creds(user, category_id, score):
    """Adds creds once per quiz, however many times the last answer is submitted."""
    if not store.mark_quiz_completed(user, category_id, score):
        return False
    points = db.reference(f"points/{user}")
    points.transaction(lambda current: {"point": int((current or {}).get("point") or 0) + int(score)})
    db.reference(f"points_log/{user}").push({"points": score,
                                             "at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    return True


# ---------- Job posts (alumni) ----------

def post_job(session_id, details, company, profile, description, rounds, interview_date, last_date, attachment=None):
    """Create a job post visible to every student and faculty member. Returns (post_id, error)."""
    company, profile = _clean(company, 120), _clean(profile, 120)
    description, rounds = _clean(description, 6000), _clean(rounds, 10)
    if not company or not profile:
        return None, "Company and role are required."
    for value in (interview_date, last_date):
        if value:
            try:
                datetime.date.fromisoformat(value)
            except ValueError:
                return None, "Please enter valid dates."
    if attachment:
        error = store.validate_upload(attachment, store.DOCUMENT_TYPES, 10)
        if error:
            return None, error
    post_id = str(uuid.uuid4())
    db.reference(f"interview_posts/{post_id}").set({
        "post_id": post_id, "company_name": company, "profile": profile, "description": description,
        "rounds": rounds, "interview_date": interview_date or "", "last_date": last_date or "",
        "posted_by": session_id, "posted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "sender_name": f"{details.get('firstname', '')} {details.get('lastname', '')}".strip(),
        "sender_rollnumber": details.get("roll", ""),
    })
    # New post shows as unseen for every student and faculty member, in one write
    users = all_users()
    readers = [uid for uid, u in users.items() if u.get("role") == "student"] + list((_get("faculty") or {}).keys())
    if readers:
        db.reference().update({f"view_interview_post_status/{uid}/notification/{post_id}/status": {"isopen": False}
                               for uid in readers})
    if attachment:
        try:
            store.add_attachment(post_id, attachment)
        except Exception:
            return post_id, "Job posted, but the attachment could not be uploaded."
    return post_id, None


# ---------- Faculty ----------

def faculty_overview(session_id):
    from .dashboard import leaderboard, latest_jobs, parallel, upcoming_events
    r = parallel(users=all_users, events=lambda: _get("event_notification") or {},
                 quizzes=store.categories, upcoming=lambda: upcoming_events(limit=3), jobs=lambda: latest_jobs(limit=3))
    users = r["users"]
    my_events = sum(1 for rec in r["events"].values()
                    if session_id in (((rec or {}).get("details") or {}).get("sender_id"), ((rec or {}).get("details") or {}).get("session_id")))
    top = []
    for rank, (uid, creds) in enumerate(leaderboard(users)[:5], start=1):
        top.append({**public_profile(users[uid]), "rank": rank, "creds": creds})
    return {"students": sum(1 for u in users.values() if u.get("role") == "student"),
            "alumni": sum(1 for u in users.values() if u.get("role") == "alumni"),
            "my_events": my_events, "quiz_count": len(r["quizzes"]),
            "upcoming": r["upcoming"], "latest_jobs": r["jobs"], "top": top}


def quiz_admin_list():
    members = {uid for uid, u in all_users().items() if u.get("role") in ("student", "alumni")}
    # Same people the results page lists (completions by deleted accounts aren't counted)
    completed = {uid: v for uid, v in (_get("quiz/completed") or {}).items() if uid in members}
    items = []
    for c in store.categories():
        done = sum(1 for per_user in completed.values() if f"c{c.id}" in (per_user or {}))
        items.append({"category": c, "questions": len(store.questions(c.id)), "completed": done})
    return items


def parse_quiz_questions(post):
    """Questions from the create-quiz form (question_<i>, opt<1-4>_<i>, correct_<i>). Returns (questions, error)."""
    questions, i = [], 0
    while f"question_{i}" in post and i < 50:
        text = _clean(post.get(f"question_{i}"), 500)
        options = [_clean(post.get(f"opt{n}_{i}"), 200) for n in range(1, 5)]
        correct = post.get(f"correct_{i}")
        i += 1
        if not text and not any(options):
            continue  # an empty row left in the form
        if not text or sum(1 for o in options if o) < 2:
            return None, f"Question {len(questions) + 1} needs its text and at least two options."
        if correct not in ("1", "2", "3", "4") or not options[int(correct) - 1]:
            return None, f"Pick the correct answer for question {len(questions) + 1}."
        questions.append({"question": text, "opt_1": options[0], "opt_2": options[1], "opt_3": options[2],
                          "opt_4": options[3], "right_opt": options[int(correct) - 1]})
    if not questions:
        return None, "Add at least one question."
    return questions, None


def quiz_results(category_id, batch=""):
    users = all_users()
    completed = _get("quiz/completed") or {}
    attempted = set(store.attempt_users(category_id))
    rows = []
    for uid, u in users.items():
        if u.get("role") not in ("student", "alumni") or (batch and str(u.get("batch")) != batch):
            continue
        done = ((completed.get(uid) or {}).get(f"c{category_id}")) or None
        status = "completed" if done else ("in_progress" if uid in attempted else "not_started")
        rows.append({**public_profile(u), "status": status, "score": (done or {}).get("score")})
    order = {"completed": 0, "in_progress": 1, "not_started": 2}
    rows.sort(key=lambda r: (order[r["status"]], r["roll"] or ""))
    batches = sorted({str(u.get("batch")) for u in users.values() if u.get("batch")}, reverse=True)
    return {"rows": rows, "batches": batches,
            "counts": {k: sum(1 for r in rows if r["status"] == k) for k in order}}
