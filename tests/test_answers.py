from baza.models import Answer, Notification, Reply

from .base import ApiTest


class Answering(ApiTest):
    def setUp(self):
        super().setUp()
        self.q = self.question(author=self.aline)

    def test_visitors_cannot_answer(self):
        response = self.post("/api/answers", {"question_id": self.q.id, "body": "<p>Hello</p>"})
        self.assertEqual((response.status_code, response.data), (401, {"error": "Log in to answer."}))

    def test_an_answer_comes_back_in_the_shape_the_page_draws(self):
        response = self.as_user(self.eric).post(
            "/api/answers", {"question_id": self.q.id, "body": "<p>Go to the <strong>sector</strong> office.</p>"}
        )
        self.assertEqual(response.status_code, 201)
        data = response.data["data"]
        self.assertEqual(
            {
                key: data[key]
                for key in [
                    "question_id",
                    "author",
                    "author_id",
                    "isOfficial",
                    "upvotes",
                    "downvotes",
                    "confirmations",
                    "isConfirmed",
                    "replies",
                ]
            },
            {
                "question_id": self.q.id,
                "author": "Eric Habimana",
                "author_id": self.eric.id,
                "isOfficial": False,
                "upvotes": 0,
                "downvotes": 0,
                "confirmations": 0,
                "isConfirmed": False,
                "replies": [],
            },
        )
        self.assertEqual(data["author_verification"], {"type": "professional", "label": "Accountant"})

    def test_dangerous_html_is_removed_before_it_is_stored(self):
        body = '<h3>Steps</h3><ol><li onclick="x()">One</li></ol><script>alert(1)</script><img src=x onerror=alert(1)><a href="javascript:alert(1)">bad</a><a href="https://irembo.gov.rw">good</a>'
        self.as_user(self.eric).post("/api/answers", {"question_id": self.q.id, "body": body})
        stored = Answer.objects.get().body
        for bad in ["script", "onclick", "onerror", "javascript:", "<img"]:
            self.assertNotIn(bad, stored)
        self.assertIn("<h3>Steps</h3><ol><li>One</li></ol>", stored)
        self.assertIn('href="https://irembo.gov.rw"', stored)

    def test_an_answer_that_shows_nothing_is_refused(self):
        self.as_user(self.eric)
        for body in ["", "<p> </p>", "<script>alert(1)</script>"]:
            self.assertEqual(
                self.post("/api/answers", {"question_id": self.q.id, "body": body}).data,
                {"error": "The answer is empty."},
            )
        self.assertEqual(self.post("/api/answers", {"question_id": 99999, "body": "<p>x</p>"}).status_code, 404)

    def test_the_asker_and_the_followers_are_told(self):
        self.q.followers.add(self.moderator, self.eric)
        self.as_user(self.eric).post("/api/answers", {"question_id": self.q.id, "body": "<p>Here.</p>"})
        told = set(Notification.objects.values_list("user__name", "type"))
        self.assertEqual(told, {("Aline Uwase", "answer"), ("Mod", "answer")})


class AroundAnAnswer(ApiTest):
    def setUp(self):
        super().setUp()
        self.q = self.question(author=self.aline)
        self.a = self.answer(self.q, author=self.eric)

    def test_votes_on_answers_but_not_on_your_own(self):
        self.as_user(self.eric)
        self.assertEqual(self.post("/api/answers/upvote", {"answerId": self.a.id}).status_code, 403)
        self.as_user(self.aline)
        up = self.post("/api/answers/upvote", {"answerId": self.a.id}).data["data"]
        self.assertEqual(up, {"reactions": {"upvotes": 1, "downvotes": 0}, "isUpvoted": True, "isDownvoted": False})
        shown = self.client.get(f"/api/questions/{self.q.id}").data["data"]["answers"][0]
        self.assertEqual((shown["upvotes"], shown["isUpvoted"]), (1, True))
        down = self.post("/api/answers/downvote", {"answerId": self.a.id}).data["data"]
        self.assertEqual(down["reactions"], {"upvotes": 0, "downvotes": 1})

    def test_replies_are_plain_text_and_the_writer_is_told(self):
        self.as_user(self.aline)
        response = self.post(f"/api/answers/{self.a.id}/replies", {"body": " Thanks <b>a lot</b> & more "})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["data"]["body"], "Thanks &lt;b&gt;a lot&lt;/b&gt; &amp; more")
        self.assertEqual(response.data["data"]["author"], "Aline Uwase")
        self.assertEqual(
            self.post(f"/api/answers/{self.a.id}/replies", {"body": "  "}).data, {"error": "The reply is empty."}
        )
        self.post(f"/api/answers/{self.a.id}/replies", {"body": "x" * 900})
        self.assertEqual(len(Reply.objects.order_by("-id").first().body), 500)
        self.assertEqual(Notification.objects.filter(user=self.eric, type="reply").count(), 2)
        shown = self.client.get(f"/api/questions/{self.q.id}").data["data"]["answers"][0]["replies"]
        self.assertEqual(len(shown), 2)

    def test_still_correct_toggles_and_keeps_the_latest_date(self):
        self.as_user(self.eric)
        self.assertEqual(self.post(f"/api/answers/{self.a.id}/confirm").status_code, 403)
        self.as_user(self.aline)
        on = self.post(f"/api/answers/{self.a.id}/confirm").data["data"]
        self.assertEqual((on["confirmations"], on["isConfirmed"]), (1, True))
        self.assertIsNotNone(on["last_confirmed_at"])
        self.assertEqual(Notification.objects.get().type, "confirmed")
        shown = self.client.get(f"/api/questions/{self.q.id}").data["data"]["answers"][0]
        self.assertEqual((shown["confirmations"], shown["isConfirmed"]), (1, True))
        off = self.post(f"/api/answers/{self.a.id}/confirm").data["data"]
        self.assertEqual(off, {"confirmations": 0, "isConfirmed": False, "last_confirmed_at": None})
