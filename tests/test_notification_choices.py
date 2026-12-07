"""Choosing which notifications to receive."""

from baza.models import Notification

from .base import ApiTest

ALL_ON = {
    "answer": True,
    "reply": True,
    "accepted": True,
    "confirmed": True,
    "feedback": True,
    "request": True,
    "recheck": True,
    "question": True,
}


class NotificationChoicesTest(ApiTest):
    def put(self, choices):
        return self.client.put("/api/users/me/notifications", {"choices": choices}, format="json")

    def kinds(self, user):
        return list(Notification.objects.filter(user=user).order_by("id").values_list("type", flat=True))

    def test_everything_is_on_at_first(self):
        self.assertEqual(self.client.get("/api/users/me/notifications").status_code, 401)
        self.as_user(self.aline)
        self.assertEqual(self.client.get("/api/users/me/notifications").data, {"data": {"choices": ALL_ON}})

    def test_changing_one_choice_keeps_the_others(self):
        self.as_user(self.aline)
        self.assertEqual(self.put({"answer": False}).data["data"]["choices"], {**ALL_ON, "answer": False})
        self.assertEqual(
            self.put({"reply": False}).data["data"]["choices"], {**ALL_ON, "answer": False, "reply": False}
        )
        self.assertEqual(self.put({"answer": True}).data["data"]["choices"], {**ALL_ON, "reply": False})
        self.aline.refresh_from_db()
        self.assertEqual(self.aline.muted_notifications, ["reply"])

    def test_bad_requests_are_refused(self):
        self.as_user(self.aline)
        for choices in ({"hidden": False}, {"answer": "no"}, {"unknown": True}, ["answer"], None):
            response = self.put(choices)
            self.assertEqual(response.status_code, 400, choices)
            self.assertIn("error", response.data)
        self.assertEqual(self.client.get("/api/users/me/notifications").data["data"]["choices"], ALL_ON)

    def test_a_switched_off_kind_is_not_delivered_and_the_others_are(self):
        question = self.question(author=self.aline)
        self.as_user(self.aline)
        self.put({"answer": False})

        self.as_user(self.eric)
        answer = self.post("/api/answers", {"question_id": question.id, "body": "<p>Go to the office.</p>"}).data
        self.assertEqual(self.kinds(self.aline), [])

        # Eric still hears about a reply to his answer, and Aline's choice is hers alone.
        answer_id = answer["data"]["id"] if "data" in answer else answer["id"]
        self.as_user(self.aline)
        self.post(f"/api/answers/{answer_id}/replies", {"body": "Thank you"})
        self.assertEqual(self.kinds(self.eric), ["reply"])

        self.put({"answer": True})
        self.as_user(self.moderator)
        self.post("/api/answers", {"question_id": question.id, "body": "<p>Another way.</p>"})
        self.assertEqual(self.kinds(self.aline), ["answer"])

    def test_a_hidden_post_is_always_told(self):
        question = self.question(author=self.aline)
        self.as_user(self.aline)
        self.put({kind: False for kind in ALL_ON})
        self.as_user(self.moderator)
        self.post(f"/api/moderation/cases/question/{question.id}", {"action": "hide"})
        self.assertEqual(self.kinds(self.aline), ["hidden"])

    def test_topic_followers_who_switched_it_off_are_skipped(self):
        self.ids.followers.add(self.aline, self.moderator)
        self.as_user(self.aline)
        self.put({"question": False})
        self.as_user(self.eric)
        self.post("/api/questions", {"title": "Where do I renew a passport?", "category_id": self.ids.id})
        self.assertEqual(self.kinds(self.aline), [])
        self.assertEqual(self.kinds(self.moderator), ["question"])
