import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import dashboard
from .auth import firebase_token_required
from .firebase import database


def _user_counts():
    member_records = database.child("users").get().val() or {}
    faculty_records = database.child("faculty").get().val() or {}

    member_roles = [
        (record or {}).get("details", {}).get("role")
        for record in member_records.values()
        if isinstance((record or {}).get("details"), dict)
    ]
    faculty_count = sum(
        1
        for record in faculty_records.values()
        if isinstance((record or {}).get("details"), dict)
        and (record or {}).get("details", {}).get("role") == "faculty"
    )
    student_count = member_roles.count("student")
    alumni_count = member_roles.count("alumni")

    return {
        "total_users": student_count + alumni_count + faculty_count,
        "students": student_count,
        "alumni": alumni_count,
        "faculty": faculty_count,
    }


@csrf_exempt
@require_POST
@firebase_token_required
def chat_search(request):
    if len(request.body) > 4096:
        return JsonResponse({"error": "request too large"}, status=413)

    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid JSON"}, status=400)

    if not isinstance(body, dict):
        return JsonResponse({"error": "JSON object required"}, status=400)

    query = body.get("query")
    if not isinstance(query, str) or not 2 <= len(query.strip()) <= 120:
        return JsonResponse(
            {"error": "query must be between 2 and 120 characters."},
            status=400,
        )

    try:
        limit = int(body.get("limit", 10))
    except (TypeError, ValueError):
        return JsonResponse({"error": "limit must be an integer."}, status=400)
    if not 1 <= limit <= 20:
        return JsonResponse({"error": "limit must be between 1 and 20."}, status=400)

    include_counts = body.get("include_counts", False)
    if not isinstance(include_counts, bool):
        return JsonResponse({"error": "include_counts must be a boolean."}, status=400)

    people_role = body.get("people_role")
    if people_role not in (None, "student", "alumni"):
        return JsonResponse(
            {"error": "people_role must be student or alumni."},
            status=400,
        )

    result = dashboard.search(query, limit=limit)
    if include_counts:
        result["counts"] = _user_counts()
    if people_role:
        from . import portal

        directory = portal.directory(role=people_role, limit=limit)
        result["people"] = directory["people"]
        result["people_role"] = people_role
        result["people_total"] = directory["total"]
        result["people_limited"] = directory["limited"]
    return JsonResponse(result)
