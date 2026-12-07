"""Pages for link previews and search engines: one per question, the sitemap, robots.txt."""

import json
import re
from unittest import mock

from django.test import override_settings

from baza import pages
from baza.models import AnswerVote

from .base import ApiTest

INDEX = """<!doctype html>
<html lang="en">
  <head>
    <title>Baza Rwanda · Ask how things work in Rwanda</title>
    <meta
      name="description"
      content="The general description."
    />
    <meta property="og:type" content="website" />
    <meta property="og:url" content="https://example.rw/" />
    <meta property="og:title" content="General title" />
    <meta
      property="og:description"
      content="General preview."
    />
    <meta property="og:image" content="https://example.rw/share.png" />
    <meta name="twitter:title" content="General title" />
    <script type="module" src="/assets/app.js"></script>
  </head>
  <body>
    <div id="app"></div>
  </body>
</html>
"""


@override_settings(SITE_URL="https://example.rw")
class PagesTest(ApiTest):
    def setUp(self):
        super().setUp()
        pages.forget_shell()
        patcher = mock.patch("baza.pages.fetch_shell", return_value=INDEX)
        self.fetch = patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(pages.forget_shell)

    def page(self, path):
        response = self.client.get(path)
        return response, response.content.decode()


class QuestionPageTest(PagesTest):
    def test_the_page_carries_the_question_and_its_best_answer(self):
        question = self.question(body="I lost it last week.")
        self.answer(question, body="<p>Go to the sector office.</p><p>Bring a police report.</p>")
        response, text = self.page(f"/questions/{question.id}")

        self.assertEqual(response.status_code, 200)
        self.assertIn("<title>How do I replace a lost national ID? · Baza Rwanda</title>", text)
        self.assertIn('<meta property="og:title" content="How do I replace a lost national ID?" />', text)
        self.assertIn('content="Go to the sector office. Bring a police report."', text)
        address = f"https://example.rw/questions/{question.id}/how-do-i-replace-a-lost-national-id"
        self.assertIn(f'<link rel="canonical" href="{address}" />', text)
        self.assertIn(f'<meta property="og:url" content="{address}" />', text)
        # The text is in the page before any JavaScript runs.
        self.assertIn("<p>I lost it last week.</p>", text)
        self.assertIn("<p>Bring a police report.</p>", text)
        self.assertIn("Eric Habimana", text)

    def test_the_general_tags_are_replaced_and_the_rest_of_the_page_is_kept(self):
        question = self.question()
        _, text = self.page(f"/questions/{question.id}")
        self.assertNotIn("General", text)
        self.assertNotIn("Ask how things work", text)
        self.assertEqual(text.count("<title>"), 1)
        self.assertEqual(text.count('property="og:type"'), 1)
        self.assertIn('<meta property="og:image" content="https://example.rw/share.png" />', text)
        self.assertIn('<script type="module" src="/assets/app.js"></script>', text)

    def test_any_slug_opens_the_question(self):
        question = self.question()
        for path in (f"/questions/{question.id}/an-old-title", f"/questions/{question.id}/how-do-i"):
            response, text = self.page(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("how-do-i-replace-a-lost-national-id", text)

    def test_what_people_wrote_cannot_break_out_of_the_page(self):
        question = self.question(title='"><script>alert(1)</script>', body="</script><img src=x onerror=alert(1)>")
        _, text = self.page(f"/questions/{question.id}")
        self.assertNotIn("<script>alert(1)", text)
        self.assertNotIn("<img", text)
        self.assertEqual(text.count("</script>"), 2)  # the app's own and the structured data

    def test_structured_data_names_the_accepted_answer(self):
        question = self.question()
        first = self.answer(question, body="<p>First.</p>")
        solution = self.answer(question, author=self.aline, body="<p>The solution.</p>")
        question.accepted_answer = solution
        question.save()
        _, text = self.page(f"/questions/{question.id}")

        data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S).group(1))
        entity = data["mainEntity"]
        self.assertEqual(data["@type"], "QAPage")
        self.assertEqual(entity["answerCount"], 2)
        self.assertEqual(entity["acceptedAnswer"]["text"], "The solution.")
        self.assertEqual(entity["acceptedAnswer"]["author"]["url"], f"https://example.rw/users/{self.aline.id}")
        self.assertEqual([answer["text"] for answer in entity["suggestedAnswer"]], ["First."])
        self.assertTrue(entity["suggestedAnswer"][0]["url"].endswith(f"#answer-{first.id}"))
        self.assertIn('content="The solution."', text)

    def test_without_a_solution_the_most_useful_answer_is_the_preview(self):
        question = self.question()
        self.answer(question, body="<p>Less useful.</p>")
        useful = self.answer(question, author=self.aline, body="<p>More useful.</p>")
        AnswerVote.objects.create(answer=useful, user=self.moderator, value=1)
        _, text = self.page(f"/questions/{question.id}")
        self.assertIn('<meta name="description" content="More useful." />', text)
        self.assertNotIn("acceptedAnswer", text)

    def test_a_question_without_answers_uses_its_own_text(self):
        question = self.question(body="word " * 100)
        _, text = self.page(f"/questions/{question.id}")
        description = re.search(r'<meta name="description" content="(.*?)" />', text).group(1)
        self.assertTrue(description.endswith("word…"))
        self.assertLessEqual(len(description), 201)
        self.assertIn("No answer yet.", text)

    def test_hidden_posts_do_not_appear(self):
        hidden = self.question(hidden=True)
        question = self.question(title="Where do I pay the patente?")
        self.answer(question, body="<p>Secret.</p>", hidden=True)
        response, text = self.page(f"/questions/{hidden.id}")
        self.assertEqual(response.status_code, 404)
        self.assertIn("General title", text)  # the app itself, which shows "not found"
        _, text = self.page(f"/questions/{question.id}")
        self.assertNotIn("Secret.", text)

    def test_a_closed_account_has_no_name_and_no_link(self):
        question = self.question()
        self.eric.name, self.eric.is_active = "", False
        self.eric.save()
        self.answer(question)
        _, text = self.page(f"/questions/{question.id}")
        self.assertIn("<strong>Anonymous</strong>", text)
        self.assertNotIn(f"/users/{self.eric.id}", text)

    def test_the_frontend_page_is_fetched_once_and_survives_an_outage(self):
        question = self.question()
        self.page(f"/questions/{question.id}")
        self.page(f"/questions/{question.id}")
        self.assertEqual(self.fetch.call_count, 1)

        self.fetch.side_effect = OSError("down")
        pages._shell["at"] = -1e9  # the copy is old
        with self.assertLogs("baza.pages", "WARNING"):
            _, text = self.page(f"/questions/{question.id}")
        self.assertIn('src="/assets/app.js"', text)

    def test_without_the_frontend_the_text_is_still_readable(self):
        self.fetch.side_effect = OSError("down")
        question = self.question()
        with self.assertLogs("baza.pages", "WARNING"):
            response, text = self.page(f"/questions/{question.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("<h1", text)
        self.assertIn("How do I replace a lost national ID?", text)

    def test_other_addresses_under_questions_are_the_app_itself(self):
        for path in ("/questions/ask", "/questions", "/questions/12/a/b"):
            response, text = self.page(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn("General title", text)

    def test_only_reading_is_allowed(self):
        question = self.question()
        self.assertEqual(self.client.post(f"/questions/{question.id}").status_code, 405)


class SlugTest(PagesTest):
    def test_slugs(self):
        self.assertEqual(self.question(title="Où payer l'impôt à Kigali ?").slug, "ou-payer-limpot-a-kigali")
        self.assertEqual(self.question(title="???").slug, "")
        long = self.question(title="word " * 30).slug
        self.assertLessEqual(len(long), 60)
        self.assertFalse(long.endswith("-"))

    def test_the_api_gives_the_slug(self):
        question = self.question()
        data = self.client.get(f"/api/questions/{question.id}").json()["data"]
        self.assertEqual(data["question"]["slug"], "how-do-i-replace-a-lost-national-id")
        self.assertEqual(self.client.get("/api/questions").json()["questions"][0]["slug"], question.slug)

    def test_a_title_without_letters_has_an_address_without_slug(self):
        question = self.question(title="???")
        _, text = self.page(f"/questions/{question.id}")
        self.assertIn(f'<link rel="canonical" href="https://example.rw/questions/{question.id}" />', text)


class SitemapTest(PagesTest):
    def test_the_sitemap_lists_visible_questions(self):
        question = self.question()
        hidden = self.question(hidden=True, title="Hidden one")
        response, text = self.page("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/xml"))
        self.assertIn(
            f"<loc>https://example.rw/questions/{question.id}/how-do-i-replace-a-lost-national-id</loc>", text
        )
        self.assertIn(f"<lastmod>{question.created_at.date().isoformat()}</lastmod>", text)
        self.assertNotIn(f"/questions/{hidden.id}", text)
        self.assertIn("<loc>https://example.rw/</loc>", text)

    def test_robots_points_to_the_sitemap(self):
        response, text = self.page("/robots.txt")
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        self.assertIn("Sitemap: https://example.rw/sitemap.xml", text)
        self.assertIn("Disallow: /api/", text)
