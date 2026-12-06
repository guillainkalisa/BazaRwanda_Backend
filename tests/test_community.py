from baza.models import Notification, Report

from .base import ApiTest


class Notifications(ApiTest):
    def test_the_bell_lists_mine_newest_first_and_marks_them_read(self):
        question = self.question(author=self.aline)
        self.assertEqual(self.client.get("/api/notifications").status_code, 401)
        Notification.objects.create(user=self.aline, type="answer", actor=self.eric, question=question)
        Notification.objects.create(
            user=self.aline, type="question", actor=self.eric, question=question, category=self.ids
        )
        Notification.objects.create(user=self.eric, type="answer", actor=self.aline, question=question)

        self.as_user(self.aline)
        data = self.client.get("/api/notifications").data
        self.assertEqual(data["unread"], 2)
        self.assertEqual([item["type"] for item in data["notifications"]], ["question", "answer"])
        first = data["notifications"][0]
        self.assertEqual(
            {key: first[key] for key in ["actor", "question_id", "question_title", "topic", "read"]},
            {
                "actor": "Eric Habimana",
                "question_id": question.id,
                "question_title": question.title,
                "topic": "IDs & Documents",
                "read": False,
            },
        )
        self.assertEqual(self.post("/api/notifications/read").data, {"data": {"unread": 0}})
        self.assertEqual(Notification.objects.filter(user=self.eric, read=False).count(), 1)


class ReportsAndModeration(ApiTest):
    def setUp(self):
        super().setUp()
        self.q = self.question(author=self.aline)
        self.a = self.answer(self.q, author=self.eric)

    def report(self, **changes):
        body = {"target_type": "answer", "target_id": self.a.id, "reason": "wrong", "details": "It changed."}
        body.update(changes)
        return self.post("/api/reports", body)

    def test_reporting_rules(self):
        self.assertEqual(self.report().status_code, 401)
        self.as_user(self.eric)
        self.assertEqual(self.report().data, {"error": "You cannot report your own post."})
        self.as_user(self.aline)
        self.assertEqual(self.report(reason="boring").data, {"error": "Choose a reason."})
        self.assertEqual(self.report(target_id=99999).status_code, 404)
        self.assertEqual(self.report(target_type="user").status_code, 404)
        self.assertEqual(self.report().status_code, 201)
        self.assertEqual(self.report(reason="spam").status_code, 201)  # twice changes nothing
        self.assertEqual(list(Report.objects.values_list("reason", "details")), [("wrong", "It changed.")])

    def test_only_moderators_see_and_decide_cases(self):
        for user, code in [(None, 401), (self.aline, 403)]:
            self.as_user(user)
            self.assertEqual(self.client.get("/api/moderation/cases").status_code, code)
            self.assertEqual(
                self.post(f"/api/moderation/cases/answer/{self.a.id}", {"action": "hide"}).status_code, code
            )
        self.assertFalse(Report.objects.exists())

    def test_hiding_removes_the_post_everywhere_and_tells_the_author(self):
        self.as_user(self.aline)
        self.report()
        self.post(f"/api/questions/{self.q.id}/accept", {"answer_id": self.a.id})
        Notification.objects.all().delete()

        self.as_user(self.moderator)
        case = self.client.get("/api/moderation/cases").data["cases"][0]
        self.assertEqual(
            {key: case[key] for key in ["target_type", "target_id", "question_id", "author", "hidden", "status"]},
            {
                "target_type": "answer",
                "target_id": self.a.id,
                "question_id": self.q.id,
                "author": "Eric Habimana",
                "hidden": False,
                "status": "open",
            },
        )
        self.assertEqual(case["reports"][0]["reporter"], "Aline Uwase")
        self.assertEqual(self.post(f"/api/moderation/cases/answer/{self.a.id}", {"action": "nuke"}).status_code, 400)

        done = self.post(f"/api/moderation/cases/answer/{self.a.id}", {"action": "hide"}).data["data"]
        self.assertEqual(done, {"hidden": True, "status": "resolved", "resolved_action": "hide"})
        self.assertEqual(self.client.get("/api/moderation/cases").data["cases"], [])
        self.assertEqual(len(self.client.get("/api/moderation/cases?status=resolved").data["cases"]), 1)

        told = Notification.objects.get()
        self.assertEqual((told.user, told.type, told.actor), (self.eric, "hidden", None))

        self.as_user(None)
        detail = self.client.get(f"/api/questions/{self.q.id}").data["data"]
        self.assertEqual(
            (detail["answers"], detail["question"]["answers"], detail["question"]["accepted_answer_id"]), ([], 0, None)
        )
        self.assertEqual(self.client.get(f"/api/users/{self.eric.id}").data["data"]["answers"], [])
        self.as_user(self.aline)
        self.assertEqual(self.post("/api/answers/upvote", {"answerId": self.a.id}).status_code, 404)

        self.as_user(self.moderator)
        back = self.post(f"/api/moderation/cases/answer/{self.a.id}", {"action": "restore"}).data["data"]
        self.assertEqual(back, {"hidden": False, "status": "resolved", "resolved_action": "keep"})
        self.as_user(None)
        self.assertEqual(len(self.client.get(f"/api/questions/{self.q.id}").data["data"]["answers"]), 1)

    def test_a_hidden_question_disappears_with_its_answers(self):
        self.as_user(self.eric)
        self.report(target_type="question", target_id=self.q.id, reason="private")
        self.as_user(self.moderator)
        self.post(f"/api/moderation/cases/question/{self.q.id}", {"action": "hide"})
        self.as_user(None)
        self.assertEqual(self.client.get("/api/questions").data["questions"], [])
        self.assertEqual(self.client.get("/api/questions?page=1").data["total"], 0)
        self.assertEqual(self.client.get(f"/api/questions/{self.q.id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/users/{self.eric.id}").data["data"]["answers"], [])

    def test_keeping_closes_the_case_without_hiding(self):
        self.as_user(self.aline)
        self.report()
        self.as_user(self.moderator)
        kept = self.post(f"/api/moderation/cases/answer/{self.a.id}", {"action": "keep"}).data["data"]
        self.assertEqual(kept, {"hidden": False, "status": "resolved", "resolved_action": "keep"})
        self.assertEqual(Notification.objects.filter(type="hidden").count(), 0)
