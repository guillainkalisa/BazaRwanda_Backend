from datetime import timedelta

from django.utils import timezone

from baza.models import Notification, Question, QuestionVote

from .base import ApiTest


class Reading(ApiTest):
    def test_visitors_can_read_everything(self):
        question = self.question()
        self.answer(question)
        for path in [
            "/api/categories",
            "/api/questions",
            f"/api/questions/categories/{self.ids.id}",
            f"/api/questions/{question.id}",
        ]:
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_list_has_the_fields_the_feed_reads(self):
        question = self.question(author=self.eric, body="Lost last week.")
        self.answer(question)
        QuestionVote.objects.create(question=question, user=self.aline, value=1)
        item = self.client.get("/api/questions").data["questions"][0]
        self.assertEqual(
            {
                key: item[key]
                for key in [
                    "id",
                    "title",
                    "body",
                    "category_id",
                    "author",
                    "author_id",
                    "upvotes",
                    "answers",
                    "isVerified",
                ]
            },
            {
                "id": question.id,
                "title": question.title,
                "body": "Lost last week.",
                "category_id": self.ids.id,
                "author": "Eric Habimana",
                "author_id": self.eric.id,
                "upvotes": 1,
                "answers": 1,
                "isVerified": True,
            },
        )
        self.assertEqual(item["author_verification"], {"type": "professional", "label": "Accountant"})
        self.assertTrue(item["created_at"].endswith("Z"))

    def test_detail_has_answers_tags_related_and_my_own_state(self):
        question = self.question()
        other = self.question(title="Another one", category=self.taxes)
        answer = self.answer(question)
        self.as_user(self.aline)
        self.post("/api/questions/upvote", {"questionId": question.id})
        self.post(f"/api/questions/{other.id}/follow")

        data = self.client.get(f"/api/questions/{question.id}").data["data"]
        self.assertEqual(data["question"]["id"], question.id)
        self.assertEqual([item["id"] for item in data["answers"]], [answer.id])
        self.assertEqual(data["answers"][0]["replies"], [])
        self.assertEqual(data["relatedQuestions"][0]["id"], other.id)
        self.assertEqual(
            data["pageHeaderInfo"],
            {
                "question_category": "IDs & Documents",
                "question_category_names": self.ids.names,
                "upvotes": 1,
                "downvotes": 0,
                "isUpvoted": True,
                "isDownvoted": False,
                "isFollowing": False,
                "meToo": False,
                "me_too": 0,
            },
        )
        self.assertTrue(self.client.get(f"/api/questions/{other.id}").data["data"]["pageHeaderInfo"]["isFollowing"])
        self.assertEqual(self.client.get("/api/questions/99999").status_code, 404)

    def test_status_says_trending_only_for_recent_active_questions(self):
        self.question(title="Quiet")
        busy = self.question(title="Busy")
        old = self.question(title="Old", created_at=timezone.now() - timedelta(days=60))
        for question in (busy, old):
            for author in (self.eric, self.moderator):
                self.answer(question, author=author)
            for voter in (self.aline, self.eric):
                QuestionVote.objects.create(question=question, user=voter, value=1)
        status = {item["title"]: item["status"] for item in self.client.get("/api/questions").data["questions"]}
        self.assertEqual(status, {"Quiet": "Unresolved", "Busy": "Trending", "Old": "Active"})


class SearchAndPages(ApiTest):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.lost = self.question(title="Lost national ID", created_at=now - timedelta(hours=3))
        self.tax = self.question(
            title="Freelancer taxes",
            body="What do I declare to RRA?",
            category=self.taxes,
            created_at=now - timedelta(hours=2),
        )
        self.shop = self.question(title="Register a shop", category=self.taxes, created_at=now - timedelta(hours=1))
        self.answer(self.lost)
        self.answer(self.lost, author=self.moderator)
        self.answer(self.tax)
        QuestionVote.objects.create(question=self.tax, user=self.aline, value=1)

    def titles(self, query):
        return [item["title"] for item in self.client.get(f"/api/questions?page=1&{query}").data["questions"]]

    def test_without_page_the_whole_list_is_returned_as_before(self):
        data = self.client.get("/api/questions").data
        self.assertEqual(set(data), {"questions"})
        self.assertEqual(len(data["questions"]), 3)

    def test_search_looks_in_title_and_text_and_needs_every_word(self):
        self.assertEqual(self.titles("q=rra"), ["Freelancer taxes"])
        self.assertEqual(self.titles("q=national+lost"), ["Lost national ID"])
        self.assertEqual(self.titles("q=lost+taxes"), [])

    def test_topic_and_sorts(self):
        self.assertEqual(self.titles(f"topic={self.taxes.id}"), ["Register a shop", "Freelancer taxes"])
        self.assertEqual(self.titles("sort=newest"), ["Register a shop", "Freelancer taxes", "Lost national ID"])
        self.assertEqual(self.titles("sort=top")[0], "Freelancer taxes")
        self.assertEqual(self.titles("sort=trending")[0], "Lost national ID")
        self.assertEqual(self.titles("sort=unanswered"), ["Register a shop"])

    def test_pages(self):
        first = self.client.get("/api/questions?page=1&limit=2").data
        second = self.client.get("/api/questions?page=2&limit=2").data
        self.assertEqual((len(first["questions"]), first["total"], first["has_more"]), (2, 3, True))
        self.assertEqual((len(second["questions"]), second["page"], second["has_more"]), (1, 2, False))
        self.assertEqual(self.client.get("/api/questions?page=abc&limit=999").data["page"], 1)


class Asking(ApiTest):
    def ask(self, **changes):
        body = {
            "title": "Where do I pay?",
            "description": "For a birth certificate.",
            "tags": ["#Irembo", "irembo", "kigali"],
            "category_id": self.ids.id,
            "urgency_level": "2",
            "user_id": self.eric.id,
            "user_email": "eric@example.rw",
        }
        body.update(changes)
        return self.post("/api/questions", body)

    def test_visitors_cannot_ask(self):
        response = self.ask()
        self.assertEqual((response.status_code, response.data), (401, {"error": "Log in to ask a question."}))

    def test_the_author_is_the_token_holder_whatever_the_body_says(self):
        response = self.as_user(self.aline).ask()
        self.assertEqual(response.status_code, 201)
        created = Question.objects.get(pk=response.data["data"]["question"]["id"])
        self.assertEqual(created.author, self.aline)
        self.assertEqual(sorted(created.tags.values_list("name", flat=True)), ["irembo", "kigali"])
        self.assertEqual((created.body, created.urgency), ("For a birth certificate.", 2))

    def test_a_title_and_a_real_topic_are_required_and_tags_are_limited(self):
        self.as_user(self.aline)
        self.assertEqual(self.ask(title="  ").status_code, 400)
        self.assertEqual(self.ask(category_id=999).data, {"error": "A title and a topic are required."})
        self.assertEqual(self.ask(tags=list("abcdef")).data, {"error": "Use at most 5 tags."})

    def test_followers_of_the_topic_are_told_but_not_the_asker(self):
        self.ids.followers.add(self.eric, self.aline)
        self.as_user(self.aline).ask()
        told = Notification.objects.get()
        self.assertEqual(
            (told.user, told.type, told.actor, told.category), (self.eric, "question", self.aline, self.ids)
        )


class VotingAndFollowing(ApiTest):
    def test_vote_toggles_and_the_opposite_vote_replaces_it(self):
        question = self.question()
        self.assertEqual(self.post("/api/questions/upvote", {"questionId": question.id}).status_code, 401)
        self.as_user(self.eric)
        up = self.post("/api/questions/upvote", {"questionId": question.id}).data["data"]
        self.assertEqual(up, {"reactions": {"upvotes": 1, "downvotes": 0}, "isUpvoted": True, "isDownvoted": False})
        down = self.post("/api/questions/downvote", {"questionId": question.id}).data["data"]
        self.assertEqual(down, {"reactions": {"upvotes": 0, "downvotes": 1}, "isUpvoted": False, "isDownvoted": True})
        again = self.post("/api/questions/downvote", {"questionId": question.id}).data["data"]
        self.assertEqual(again["reactions"], {"upvotes": 0, "downvotes": 0})
        self.assertEqual(self.post("/api/questions/upvote", {"questionId": 99999}).status_code, 404)

    def test_follow_a_question_and_a_topic(self):
        question = self.question()
        self.as_user(self.eric)
        self.assertEqual(self.post(f"/api/questions/{question.id}/follow").data, {"data": {"isFollowing": True}})
        self.assertEqual(self.post(f"/api/questions/{question.id}/follow").data, {"data": {"isFollowing": False}})
        self.assertEqual(self.post(f"/api/categories/{self.taxes.id}/follow").data, {"data": {"isFollowing": True}})
        followed = {item["name"]: item["isFollowing"] for item in self.client.get("/api/categories").data["categories"]}
        self.assertEqual(followed, {"IDs & Documents": False, "Business & Taxes": True})
        self.as_user(None)
        self.assertEqual(self.post(f"/api/categories/{self.taxes.id}/follow").status_code, 401)

    def test_only_the_asker_marks_the_answer_that_solved_it(self):
        question = self.question(author=self.aline)
        answer = self.answer(question, author=self.eric)
        elsewhere = self.answer(self.question(title="Other"))
        self.as_user(self.eric)
        self.assertEqual(self.post(f"/api/questions/{question.id}/accept", {"answer_id": answer.id}).status_code, 403)
        self.as_user(self.aline)
        self.assertEqual(
            self.post(f"/api/questions/{question.id}/accept", {"answer_id": elsewhere.id}).status_code, 400
        )
        self.assertEqual(
            self.post(f"/api/questions/{question.id}/accept", {"answer_id": answer.id}).data,
            {"data": {"accepted_answer_id": answer.id}},
        )
        self.assertEqual(Notification.objects.get().type, "accepted")
        self.assertEqual(
            self.client.get(f"/api/questions/{question.id}").data["data"]["question"]["accepted_answer_id"], answer.id
        )
        self.assertEqual(
            self.post(f"/api/questions/{question.id}/accept", {"answer_id": None}).data,
            {"data": {"accepted_answer_id": None}},
        )
