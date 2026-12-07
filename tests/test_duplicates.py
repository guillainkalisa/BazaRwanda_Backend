"""Fewer duplicates: "I have this question too", and finding similar questions while asking."""

from unittest import mock

from baza import pages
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


class MarkDuplicateTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.original = self.question(author=self.eric, title="How do I replace a lost national ID?")
        self.again = self.question(author=self.aline, title="Lost my ID, what do I do?")

    def mark(self, question, original):
        original_id = original.id if original else None
        return self.post(f"/api/questions/{question.id}/duplicate", {"original_id": original_id})

    def test_only_moderators(self):
        self.assertEqual(self.mark(self.again, self.original).status_code, 401)
        self.as_user(self.aline)
        self.assertEqual(self.mark(self.again, self.original).status_code, 403)

    def test_linking_shows_everywhere_and_tells_the_asker(self):
        self.as_user(self.moderator)
        link = {"id": self.original.id, "slug": self.original.slug, "title": self.original.title}
        self.assertEqual(self.mark(self.again, self.original).data, {"data": {"duplicate_of": link}})
        self.mark(self.again, self.original)  # twice tells once

        self.assertEqual(
            self.client.get(f"/api/questions/{self.again.id}").data["data"]["question"]["duplicate_of"], link
        )
        feed = {
            question["id"]: question["duplicate_of"] for question in self.client.get("/api/questions").data["questions"]
        }
        self.assertEqual(feed, {self.again.id: link, self.original.id: None})
        told = list(Notification.objects.values_list("user_id", "type", "actor_id"))
        self.assertEqual(told, [(self.aline.id, "duplicate", None)])

    def test_a_linked_question_takes_no_new_answers_and_the_link_can_be_removed(self):
        self.as_user(self.moderator)
        self.mark(self.again, self.original)
        self.as_user(self.eric)
        refused = self.post("/api/answers", {"question_id": self.again.id, "body": "<p>Here.</p>"})
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(
            self.post("/api/answers", {"question_id": self.original.id, "body": "<p>Here.</p>"}).status_code, 201
        )

        self.as_user(self.moderator)
        self.assertEqual(self.mark(self.again, None).data, {"data": {"duplicate_of": None}})
        self.as_user(self.eric)
        self.assertEqual(
            self.post("/api/answers", {"question_id": self.again.id, "body": "<p>Here.</p>"}).status_code, 201
        )

    def test_links_never_form_a_chain(self):
        third = self.question(title="ID lost again")
        self.as_user(self.moderator)
        self.mark(third, self.again)
        self.mark(self.again, self.original)  # what pointed to `again` now points to the original
        third.refresh_from_db()
        self.assertEqual(third.duplicate_of_id, self.original.id)

        fourth = self.question(title="Another lost ID")
        self.mark(fourth, self.again)  # linking to a linked question lands on its original
        fourth.refresh_from_db()
        self.assertEqual(fourth.duplicate_of_id, self.original.id)

    def test_bad_links_are_refused(self):
        self.as_user(self.moderator)
        self.assertEqual(self.mark(self.again, self.again).status_code, 400)
        hidden = self.question(hidden=True)
        self.assertEqual(self.mark(self.again, hidden).status_code, 404)
        self.assertEqual(self.post(f"/api/questions/{self.again.id}/duplicate", {"original_id": "x"}).status_code, 404)
        self.mark(self.again, self.original)
        self.assertEqual(self.mark(self.original, self.again).status_code, 400)  # would point to itself

    def test_a_hidden_original_no_longer_closes_the_question(self):
        self.as_user(self.moderator)
        self.mark(self.again, self.original)
        self.original.hidden = True
        self.original.save()
        self.assertIsNone(self.client.get(f"/api/questions/{self.again.id}").data["data"]["question"]["duplicate_of"])
        self.as_user(self.eric)
        self.assertEqual(
            self.post("/api/answers", {"question_id": self.again.id, "body": "<p>Here.</p>"}).status_code, 201
        )

    def test_search_engines_and_suggestions_are_sent_to_the_original(self):
        self.as_user(self.moderator)
        self.mark(self.again, self.original)
        self.as_user(None)
        titles = [q["title"] for q in self.client.get("/api/questions/similar", {"title": "lost ID"}).data["questions"]]
        self.assertEqual(titles, [self.original.title])
        sitemap = self.client.get("/sitemap.xml").content.decode()
        self.assertIn(f"/questions/{self.original.id}/", sitemap)
        self.assertNotIn(f"/questions/{self.again.id}/", sitemap)
        with mock.patch("baza.pages.fetch_shell", return_value=pages.PLAIN_SHELL):
            pages.forget_shell()
            page = self.client.get(f"/questions/{self.again.id}").content.decode()
            pages.forget_shell()
        self.assertIn(f'<link rel="canonical" href="http://localhost:5173/questions/{self.original.id}/', page)
        self.assertIn("Asked before:", page)


class AnswerFeedbackTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.asked = self.question(author=self.aline)
        self.guide = self.answer(self.asked, author=self.eric)
        self.path = f"/api/answers/{self.guide.id}/feedback"

    def feedback_seen_by(self, user):
        self.as_user(user)
        return self.client.get(f"/api/questions/{self.asked.id}").data["data"]["answers"][0].get("feedback")

    def test_a_reader_says_what_was_missing_and_only_the_writer_reads_it(self):
        self.assertEqual(self.post(self.path, {"text": "The cost"}).status_code, 401)
        self.as_user(self.aline)
        self.assertEqual(self.post(self.path, {"text": "  "}).status_code, 400)
        self.assertEqual(self.post(self.path, {"text": "The cost is missing."}).status_code, 201)
        self.as_user(self.moderator)
        self.post(self.path, {"text": "Which office in Gasabo?"})

        seen = self.feedback_seen_by(self.eric)
        self.assertEqual([item["text"] for item in seen], ["Which office in Gasabo?", "The cost is missing."])
        self.assertEqual(set(seen[0]), {"text", "created_at"})  # no name
        self.assertIsNone(self.feedback_seen_by(self.aline))
        self.assertIsNone(self.feedback_seen_by(None))

    def test_the_writer_is_told_once_per_reader_without_a_name(self):
        self.as_user(self.aline)
        self.post(self.path, {"text": "The cost is missing."})
        again = self.post(self.path, {"text": "The cost and the delay are missing."})
        self.assertEqual(again.status_code, 200)
        told = list(Notification.objects.values_list("user_id", "type", "actor_id"))
        self.assertEqual(told, [(self.eric.id, "feedback", None)])
        self.assertEqual(
            [item["text"] for item in self.feedback_seen_by(self.eric)], ["The cost and the delay are missing."]
        )

    def test_not_on_your_own_answer_and_it_can_be_switched_off(self):
        self.as_user(self.eric)
        self.assertEqual(self.post(self.path, {"text": "Nothing"}).status_code, 403)
        self.client.put("/api/users/me/notifications", {"choices": {"feedback": False}}, format="json")
        self.as_user(self.aline)
        self.post(self.path, {"text": "The cost is missing."})
        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(len(self.feedback_seen_by(self.eric)), 1)  # still kept for the writer
