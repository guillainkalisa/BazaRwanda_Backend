"""The language a question is written in."""

from unittest import mock

from baza import pages
from baza.models import Question

from .base import ApiTest


class QuestionLanguage(ApiTest):
    def ask(self, **fields):
        return self.as_user(self.aline).post(
            "/api/questions", {"title": "Nabona nte indangamuntu?", "category_id": self.ids.id, **fields}
        )

    def test_asking_keeps_the_language(self):
        response = self.ask(language="rw")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["data"]["question"]["language"], "rw")

    def test_the_language_may_be_left_out(self):
        response = self.ask()
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["data"]["question"]["language"])

    def test_an_unknown_language_is_refused(self):
        for wrong in ["de", 5, ["rw"], {"a": 1}]:
            self.assertEqual(self.ask(language=wrong).status_code, 400, wrong)
        self.assertFalse(Question.objects.exists())

    def test_the_asker_can_correct_it_and_other_edits_leave_it(self):
        question = self.question(language="en")
        self.as_user(self.aline)
        path = f"/api/questions/{question.id}"
        self.client.patch(path, {"language": "rw"}, format="json")
        response = self.client.patch(path, {"title": "Indangamuntu yatakaye"}, format="json")
        self.assertEqual(response.data["data"]["question"]["language"], "rw")

    def test_the_feed_shows_one_language(self):
        kinyarwanda = self.question(language="rw")
        self.question(language="en")
        self.question()
        found = self.client.get("/api/questions?page=1&language=rw").data
        self.assertEqual([item["id"] for item in found["questions"]], [kinyarwanda.id])
        self.assertEqual(self.client.get("/api/questions?page=1&language=xx").data["total"], 3)

    def test_the_page_for_search_engines_announces_it(self):
        self.addCleanup(pages.forget_shell)
        shell = '<html class="a" lang="en"><head></head><body><div id="app"></div></body></html>'
        for language, announced in [("rw", "rw"), ("", "en")]:
            pages.forget_shell()
            question = self.question(language=language)
            with mock.patch("baza.pages.fetch_shell", return_value=shell):
                text = self.client.get(f"/questions/{question.id}").content.decode()
            self.assertIn(f'<html class="a" lang="{announced}">', text)
            self.assertEqual('"inLanguage": "rw"' in text, language == "rw")
