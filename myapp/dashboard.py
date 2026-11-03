"""Data for the signed-in member layout (sidebar + top bar), the home dashboard and search.

Reads the Realtime Database with the Admin SDK. Each function loads a whole
node once (users, points, events, ...) instead of one request per user.
"""
import datetime
from concurrent.futures import ThreadPoolExecutor

from firebase_admin import db

from . import firebase  # noqa: F401  initializes the Firebase Admin SDK
from . import chat_store, store

# Profile fields that count towards "profile complete" (plus a photo)
PROFILE_FIELDS = [
    ("firstname", "first name"), ("lastname", "last name"), ("roll", "roll number"),
    ("phone", "phone"), ("batch", "batch"), ("department", "department"),
    ("oemail", "email"), ("pmeail", "personal email"),
]

def _get(path):
    return db.reference(path).get()


def initials(first, last=""):
    letters = (first or "")[:1] + (last or "")[:1]
    return letters.upper() or "?"


# ---------- Layout (sidebar + top bar) ----------

# The database is a ~340 ms round trip away, so independent reads run side by side
_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="firebase-read")


def parallel(**calls):
    """Run independent zero-argument functions at the same time; returns {name: result}."""
    futures = {name: _pool.submit(fn) for name, fn in calls.items()}
    return {name: f.result() for name, f in futures.items()}


def _unseen(statuses):
    return sum(1 for s in (statuses or {}).values() if not ((s or {}).get("status") or {}).get("isopen", True))


def shell(session_id, details, role):
    r = parallel(
        events=lambda: _get(f"view_status/{session_id}/notification"),
        jobs=lambda: _get(f"view_interview_post_status/{session_id}/notification"),
        img=lambda: store.get_user_image(session_id),
        unread=lambda: chat_store.total_unread(session_id) if role != "faculty" else 0,
    )
    unseen_events, unseen_jobs, img = _unseen(r["events"]), _unseen(r["jobs"]), r["img"]
    return {
        "session_id": session_id,
        "me": {
            "name": f"{details.get('firstname', '')} {details.get('lastname', '')}".strip(),
            "first_name": details.get("firstname", ""),
            "initials": initials(details.get("firstname"), details.get("lastname")),
            "role": role.capitalize(),
            "department": details.get("department") or "",
            "photo": img.image.url if img else "",
            "has_photo": bool(img),
        },
        "unread_messages": r["unread"],
        "is_alumni": role == "alumni",
        "is_faculty": role == "faculty",
        "notification_count": unseen_events + unseen_jobs,
    }


# ---------- Home dashboard ----------

def _period_start(period):
    now = datetime.datetime.now(datetime.timezone.utc)
    if period == "week":
        return now - datetime.timedelta(days=7)
    if period == "month":
        return now - datetime.timedelta(days=30)
    return None


def leaderboard(users, period="all"):
    """[(uid, creds)] sorted by creds, highest first."""
    start = _period_start(period)
    if start is None:
        totals = {uid: int((rec or {}).get("point") or 0) for uid, rec in (_get("points") or {}).items()}
    else:
        totals = {}
        for uid, entries in (_get("points_log") or {}).items():
            earned = sum(int(e.get("points") or 0) for e in (entries or {}).values()
                         if datetime.datetime.fromisoformat(e["at"]) >= start)
            if earned:
                totals[uid] = earned
    ranked = [(uid, creds) for uid, creds in totals.items() if uid in users]
    return sorted(ranked, key=lambda r: r[1], reverse=True)


def profile_completion(details, has_photo):
    missing = [label for key, label in PROFILE_FIELDS if not str(details.get(key) or "").strip()]
    if not has_photo:
        missing.append("profile photo")
    total = len(PROFILE_FIELDS) + 1
    return round(100 * (total - len(missing)) / total), missing


def upcoming_events(limit=2):
    today = datetime.date.today().isoformat()
    events = []
    for rec in (_get("event_notification") or {}).values():
        e = (rec or {}).get("details") or {}
        start, end = e.get("startdate") or "", e.get("enddate") or ""
        if (end or start) >= today:
            try:
                day = datetime.date.fromisoformat(start)
            except ValueError:
                continue
            events.append({"title": e.get("title") or "Event", "start": start, "end": end,
                           "month": day.strftime("%b").upper(), "day": day.strftime("%d"),
                           "when": _date_range(start, end)})
    return sorted(events, key=lambda e: e["start"])[:limit]


def _date_range(start, end):
    fmt = lambda d: datetime.date.fromisoformat(d).strftime("%d %b %Y")
    try:
        return fmt(start) if not end or end == start else f"{fmt(start)} – {fmt(end)}"
    except ValueError:
        return start


def latest_jobs(limit=2):
    jobs = [j for j in (_get("interview_posts") or {}).values() if j]
    # Newer posts carry posted_at; older ones fall back to their interview date
    jobs.sort(key=lambda j: (j.get("posted_at") or "", j.get("interview_date") or ""), reverse=True)
    return [{"role": j.get("profile") or "Job opening", "company": j.get("company_name") or "",
             "posted_by": j.get("sender_name") or ""} for j in jobs[:limit]]


def quiz_of_the_day():
    categories = store.categories()
    if not categories:
        return None
    return categories[datetime.date.today().toordinal() % len(categories)]


def home(session_id, details, period="all", show_all=False):
    r = parallel(
        users=lambda: _get("users"),
        my_points=lambda: _get(f"points/{session_id}"),
        quizzes=lambda: _get(f"quiz/answers/{session_id}"),
        photo=lambda: store.get_user_image(session_id),
        events=upcoming_events,
        jobs=latest_jobs,
        quiz=quiz_of_the_day,
    )
    users = {uid: (rec or {}).get("details") or {} for uid, rec in (r["users"] or {}).items()}
    boards = parallel(ranked=lambda: leaderboard(users, period),
                      all_time=lambda: leaderboard(users, "all") if period != "all" else None)
    ranked = boards["ranked"]
    rows = []
    for position, (uid, creds) in enumerate(ranked, start=1):
        u = users[uid]
        rows.append({"rank": position, "name": f"{u.get('firstname', '')} {u.get('lastname', '')}".strip(),
                     "initials": initials(u.get("firstname"), u.get("lastname")), "roll": u.get("roll", ""),
                     "role": (u.get("role") or "").capitalize(), "creds": creds, "is_me": uid == session_id})
    all_time = boards["all_time"] or ranked
    my_rank = next((i for i, (uid, _) in enumerate(all_time, start=1) if uid == session_id), None)
    my_creds = int((r["my_points"] or {}).get("point") or 0)
    percent, missing = profile_completion(details, bool(r["photo"]))
    return {
        "creds": my_creds,
        "rank": my_rank,
        "quizzes_taken": len(r["quizzes"] or {}),
        "profile_percent": percent,
        "profile_missing": missing[:3],
        "leaderboard": rows if show_all else rows[:10],
        "leaderboard_total": len(rows),
        "show_all": show_all,
        "period": period,
        "events": r["events"],
        "jobs": r["jobs"],
        "quiz_of_the_day": r["quiz"],
    }


# ---------- Search ----------

def search(query, limit=20):
    q = (query or "").strip().lower()
    if len(q) < 2:
        return {"people": [], "jobs": [], "events": []}
    people = []
    for rec in (_get("users") or {}).values():
        u = (rec or {}).get("details") or {}
        name = f"{u.get('firstname', '')} {u.get('lastname', '')}".strip()
        work = ("workingat", "designation") if u.get("role") == "alumni" else ()
        haystack = " ".join(str(u.get(k) or "") for k in ("firstname", "lastname", "roll", "department", "batch",
                                                          *work)).lower()
        if q in haystack:
            # Directory-level fields only: no emails or phone numbers in search results
            people.append({"name": name, "initials": initials(u.get("firstname"), u.get("lastname")),
                           "role": (u.get("role") or "").capitalize(), "roll": u.get("roll", ""),
                           "department": u.get("department", ""), "batch": u.get("batch", ""),
                           "workingat": u.get("workingat", "") if u.get("role") == "alumni" else ""})
    jobs = [{"role": j.get("profile") or "Job opening", "company": j.get("company_name") or "",
             "posted_by": j.get("sender_name") or "", "interview_date": j.get("interview_date") or ""}
            for j in (_get("interview_posts") or {}).values()
            if j and q in " ".join(str(j.get(k) or "") for k in ("company_name", "profile", "description")).lower()]
    events = []
    for rec in (_get("event_notification") or {}).values():
        e = (rec or {}).get("details") or {}
        if q in f"{e.get('title', '')} {e.get('description', '')}".lower():
            events.append({"title": e.get("title") or "Event", "when": _date_range(e.get("startdate") or "", e.get("enddate") or "")})
    return {"people": people[:limit], "jobs": jobs[:limit], "events": events[:limit]}
