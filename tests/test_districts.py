"""The district an answer was done in."""

from unittest import mock

from baza import districts, pages
from baza.models import Answer

from .base import ApiTest


class AnswerDistrict(ApiTest):
    def write(self, **fields):
        self.asked = self.question()
        self.as_user(self.eric)
        return self.post("/api/answers", {"question_id": self.asked.id, "body": "<p>Go to the office.</p>", **fields})

    def test_there_are_thirty_districts(self):
        self.assertEqual((len(districts.NAMES), len(districts.CODES)), (30, 30))

    def test_an_answer_can_say_where_it_was_done(self):
        self.assertEqual(self.write(district="huye").data["data"]["district"], "huye")
        shown = self.client.get(f"/api/questions/{self.asked.id}").data["data"]["answers"][0]
        self.assertEqual(shown["district"], "huye")

    def test_it_may_be_left_out_and_must_be_a_real_one(self):
        self.assertIsNone(self.write().data["data"]["district"])
        self.assertIsNone(self.write(district=None).data["data"]["district"])
        for wrong in ["paris", "Huye", 3, ["huye"], {"a": 1}]:
            self.assertEqual(self.write(district=wrong).status_code, 400, wrong)

    def test_the_writer_can_change_or_remove_it_and_other_edits_leave_it(self):
        answer = self.answer(self.question(), district="huye")
        self.as_user(self.eric)
        for change, expected in [({}, "huye"), ({"district": "gasabo"}, "gasabo"), ({"district": ""}, "")]:
            response = self.client.patch(f"/api/answers/{answer.id}", {"body": "<p>New.</p>", **change}, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(Answer.objects.get().district, expected)

    def test_the_page_for_search_engines_names_it(self):
        self.addCleanup(pages.forget_shell)
        pages.forget_shell()
        question = self.question()
        self.answer(question, district="huye")
        shell = '<html lang="en"><head></head><body><div id="app"></div></body></html>'
        with mock.patch("baza.pages.fetch_shell", return_value=shell):
            self.assertIn("· Huye ·", self.client.get(f"/questions/{question.id}").content.decode())
