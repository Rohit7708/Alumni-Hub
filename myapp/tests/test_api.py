import json

from .base import AppTestCase, STUDENT


class ChatSearchApiTests(AppTestCase):
    def _post(self, query, token=None, **extra):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        return self.client.post(
            "/api/chat/search/",
            data=json.dumps({"query": query, **extra}),
            content_type="application/json",
            **headers,
        )

    def test_requires_a_valid_firebase_identity(self):
        self.assertEqual(self._post("zoho").status_code, 401)
        self.assertEqual(self._post("zoho", "not-a-token").status_code, 401)
        self.assertEqual(self._post("zoho", "fake-id:unknown-user").status_code, 403)

    def test_returns_member_search_data_without_contact_fields(self):
        response = self._post("zoho", f"fake-id:{STUDENT['uid']}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("Chitra Devi", [person["name"] for person in data["people"]])
        self.assertIn("Backend Engineer", [job["role"] for job in data["jobs"]])
        self.assertNotIn("phone", response.content.decode().lower())
        self.assertNotIn("email", response.content.decode().lower())

    def test_validates_query_and_result_limit(self):
        token = f"fake-id:{STUDENT['uid']}"
        self.assertEqual(self._post("x", token).status_code, 400)
        self.assertEqual(self._post("zoho", token, limit=21).status_code, 400)
        self.assertEqual(
            self._post("zoho", token, include_counts="yes").status_code,
            400,
        )

    def test_returns_authenticated_aggregate_user_counts(self):
        response = self._post(
            "how many users",
            f"fake-id:{STUDENT['uid']}",
            include_counts=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["counts"],
            {"total_users": 4, "students": 2, "alumni": 1, "faculty": 1},
        )

    def test_returns_names_for_requested_member_role(self):
        response = self._post(
            "what are those students name",
            f"fake-id:{STUDENT['uid']}",
            people_role="student",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["people_role"], "student")
        self.assertEqual(
            {person["name"] for person in data["people"]},
            {"Asha Kumar", "Bala Raj"},
        )
        self.assertEqual(data["people_total"], 2)
        self.assertFalse(data["people_limited"])
        self.assertNotIn("phone", response.content.decode().lower())
        self.assertNotIn("email", response.content.decode().lower())

    def test_rejects_unsupported_people_role(self):
        response = self._post(
            "list faculty",
            f"fake-id:{STUDENT['uid']}",
            people_role="faculty",
        )
        self.assertEqual(response.status_code, 400)

    def test_rejects_non_post_requests(self):
        response = self.client.get("/api/chat/search/")
        self.assertEqual(response.status_code, 405)
