"""Topic names in Kinyarwanda, English and French."""

from io import StringIO
from unittest import mock

from django.core.management import call_command

from baza import pages
from baza.management.commands.seed import TOPICS, TOPICS_FR, TOPICS_RW
from baza.models import Category, Notification

from .base import ApiTest


class TopicNames(ApiTest):
    def setUp(self):
        super().setUp()
        self.ids.name_rw, self.ids.name_fr = "Ibyangombwa", "Documents"
        self.ids.save()
        self.names = {"rw": "Ibyangombwa", "en": "IDs & Documents", "fr": "Documents"}

    def test_topics_come_in_every_language_and_fall_back_to_english(self):
        translated, not_translated = self.client.get("/api/categories").data["categories"]
        self.assertEqual(translated["names"], self.names)
        self.assertEqual(translated["name"], "IDs & Documents")
        self.assertEqual(set(not_translated["names"].values()), {"Business & Taxes"})

    def test_questions_and_notifications_carry_them_too(self):
        question = self.question()
        self.assertEqual(self.client.get("/api/questions").data["questions"][0]["category_names"], self.names)
        info = self.client.get(f"/api/questions/{question.id}").data["data"]["pageHeaderInfo"]
        self.assertEqual(info["question_category_names"], self.names)

        Notification.objects.create(user=self.eric, type="question", question=question, category=self.ids)
        Notification.objects.create(user=self.eric, type="answer", question=question)
        items = self.as_user(self.eric).client.get("/api/notifications").data["notifications"]
        self.assertEqual(
            {item["type"]: item["topic_names"] for item in items}, {"question": self.names, "answer": None}
        )

    def test_the_page_for_search_engines_uses_the_language_of_the_question(self):
        self.addCleanup(pages.forget_shell)
        shell = '<html lang="en"><head></head><body><div id="app"></div></body></html>'
        for language, shown in [("rw", "Ibyangombwa"), ("", "IDs &amp; Documents")]:
            pages.forget_shell()
            question = self.question(language=language)
            with mock.patch("baza.pages.fetch_shell", return_value=shell):
                self.assertIn(f"· {shown}</p>", self.client.get(f"/questions/{question.id}").content.decode())

    def test_seed_translates_every_topic_and_keeps_corrections(self):
        self.assertEqual((len(TOPICS_RW), len(TOPICS_FR)), (len(TOPICS), len(TOPICS)))
        call_command("seed", stdout=StringIO())
        self.assertFalse(Category.objects.filter(name_rw="").exists() or Category.objects.filter(name_fr="").exists())
        self.ids.refresh_from_db()
        self.assertEqual(self.ids.name_rw, "Ibyangombwa")
