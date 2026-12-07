"""Fewer duplicates: "I have this question too", and finding similar questions while asking."""

from baza.models import Notification

from .base import ApiTest


class MeTooTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.asked = self.question(author=self.aline)
        self.path = f"/api/questions/{self.asked.id}/me-too"

    def test_saying_it_and_taking_it_back(self):
        self.assertEqual(self.post(self.path).status_code, 401)
        self.as_user(self.eric)
        self.assertEqual(self.post(self.path).data, {"data": {"meToo": True, "me_too": 1}})
        self.as_user(self.moderator)
        self.assertEqual(self.post(self.path).data, {"data": {"meToo": True, "me_too": 2}})

        detail = self.client.get(f"/api/questions/{self.asked.id}").data["data"]
        self.assertEqual(detail["question"]["me_too"], 2)
        self.assertEqual((detail["pageHeaderInfo"]["meToo"], detail["pageHeaderInfo"]["me_too"]), (True, 2))
        self.assertEqual(self.client.get("/api/questions").data["questions"][0]["me_too"], 2)

        self.assertEqual(self.post(self.path).data, {"data": {"meToo": False, "me_too": 1}})
        self.as_user(None)
        self.assertFalse(self.client.get(f"/api/questions/{self.asked.id}").data["data"]["pageHeaderInfo"]["meToo"])

    def test_not_on_your_own_question_or_a_hidden_one(self):
        self.as_user(self.aline)
        response = self.post(self.path)
        self.assertEqual((response.status_code, response.data), (403, {"error": "This is your own question."}))
        hidden = self.question(hidden=True)
        self.as_user(self.eric)
        self.assertEqual(self.post(f"/api/questions/{hidden.id}/me-too").status_code, 404)

    def test_people_who_said_it_are_told_about_an_answer(self):
        self.as_user(self.moderator)
        self.post(self.path)
        self.as_user(self.eric)
        self.post("/api/answers", {"question_id": self.asked.id, "body": "<p>Go to the office.</p>"})
        told = Notification.objects.filter(type="answer").values_list("user_id", flat=True)
        self.assertEqual(set(told), {self.aline.id, self.moderator.id})

    def test_counts_do_not_multiply_each_other(self):
        self.answer(self.asked)
        self.answer(self.asked, author=self.moderator)
        for person in (self.eric, self.moderator):
            self.as_user(person)
            self.post(self.path)
            self.post("/api/questions/upvote", {"questionId": self.asked.id})
        summary = self.client.get("/api/questions").data["questions"][0]
        self.assertEqual((summary["me_too"], summary["answers"], summary["upvotes"]), (2, 2, 2))


class SimilarTest(ApiTest):
    def similar(self, title, **more):
        response = self.client.get("/api/questions/similar", {"title": title, **more})
        self.assertEqual(response.status_code, 200)
        return [question["title"] for question in response.data["questions"]]

    def test_finds_the_same_subject_in_other_words(self):
        self.question(title="How do I replace a lost national ID?")
        self.question(title="Where do I pay the patente?", body="My national ID was lost too.")
        self.question(title="How do I register a company?")
        self.assertEqual(
            self.similar("I lost my national ID"),
            ["How do I replace a lost national ID?", "Where do I pay the patente?"],
        )

    def test_accents_and_small_words_do_not_matter(self):
        self.question(title="Où payer l'impôt foncier à Kigali ?")
        self.assertEqual(self.similar("payer impot foncier"), ["Où payer l'impôt foncier à Kigali ?"])
        self.assertEqual(self.similar("how do I"), [])
        self.assertEqual(self.similar("passport"), [])  # one word is not enough to judge
        self.assertEqual(self.similar(""), [])

    def test_hidden_and_excluded_questions_are_left_out(self):
        mine = self.question(title="Renew a passport in Kigali")
        self.question(title="Renew a passport in Kigali quickly", hidden=True)
        self.assertEqual(self.similar("renew passport kigali"), ["Renew a passport in Kigali"])
        self.assertEqual(self.similar("renew passport kigali", exclude=mine.id), [])

    def test_answered_questions_come_first_among_equals_and_the_list_is_short(self):
        for number in range(7):
            self.question(title=f"Renew a passport in Kigali {number}")
        answered = self.question(title="Renew a passport in Kigali fast")
        self.answer(answered)
        found = self.similar("renew passport kigali")
        self.assertEqual(len(found), 5)
        self.assertEqual(found[0], "Renew a passport in Kigali fast")
