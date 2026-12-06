from baza.models import Answer, Question, Reply

from .base import ApiTest


class EditingAndDeleting(ApiTest):
    def setUp(self):
        super().setUp()
        self.q = self.question(author=self.aline, body="Old text")
        self.a = self.answer(self.q, author=self.eric)
        self.r = Reply.objects.create(answer=self.a, author=self.aline, body="Thanks")

    def patch(self, path, body):
        return self.client.patch(path, body, format="json")

    def test_only_the_writer_can_change_or_remove_a_post(self):
        paths = [f"/api/questions/{self.q.id}", f"/api/answers/{self.a.id}", f"/api/replies/{self.r.id}"]
        for path in paths:
            self.as_user(None)
            self.assertEqual(self.patch(path, {"body": "x"}).status_code, 401, path)
            self.assertEqual(self.client.delete(path).status_code, 401, path)
            self.as_user(self.moderator)
            self.assertEqual(self.patch(path, {"body": "x", "title": "x"}).status_code, 403, path)
            self.assertEqual(self.client.delete(path).status_code, 403, path)
        self.assertEqual((Question.objects.count(), Answer.objects.count(), Reply.objects.count()), (1, 1, 1))
        self.q.refresh_from_db()
        self.assertEqual(self.q.title, "How do I replace a lost national ID?")

    def test_edit_a_question(self):
        self.as_user(self.aline)
        self.assertIsNone(self.client.get(f"/api/questions/{self.q.id}").data["data"]["question"]["edited_at"])
        response = self.patch(
            f"/api/questions/{self.q.id}",
            {
                "title": "How do I replace a lost ID?",
                "description": "New text",
                "tags": ["Irembo"],
                "category_id": self.taxes.id,
            },
        )
        self.assertEqual(response.status_code, 200)
        question = response.data["data"]["question"]
        self.assertEqual(
            (question["title"], question["body"], question["category_id"]),
            ("How do I replace a lost ID?", "New text", self.taxes.id),
        )
        self.assertIsNotNone(question["edited_at"])
        self.assertEqual(response.data["data"]["tags"], [{"tag_name": "irembo"}])

        # Fields left out keep their value.
        self.patch(f"/api/questions/{self.q.id}", {"description": "Only the text"})
        self.q.refresh_from_db()
        self.assertEqual(
            (self.q.title, self.q.body, self.q.category), ("How do I replace a lost ID?", "Only the text", self.taxes)
        )
        self.assertEqual(list(self.q.tags.values_list("name", flat=True)), ["irembo"])
        self.assertEqual(self.patch(f"/api/questions/{self.q.id}", {"title": " "}).status_code, 400)

    def test_edit_an_answer_is_cleaned_and_marked(self):
        self.as_user(self.eric)
        response = self.patch(
            f"/api/answers/{self.a.id}", {"body": '<p onclick="x()">Go to the district office.</p><script>1</script>'}
        )
        self.assertEqual(response.data["data"]["body"], "<p>Go to the district office.</p>")
        self.assertIsNotNone(response.data["data"]["edited_at"])
        self.assertEqual(len(response.data["data"]["replies"]), 1)
        self.assertEqual(
            self.patch(f"/api/answers/{self.a.id}", {"body": "<p></p>"}).data, {"error": "The answer is empty."}
        )

    def test_edit_a_reply(self):
        self.as_user(self.aline)
        response = self.patch(f"/api/replies/{self.r.id}", {"body": "Thanks <b>a lot</b>"})
        self.assertEqual(response.data["data"]["body"], "Thanks &lt;b&gt;a lot&lt;/b&gt;")
        self.assertIsNotNone(response.data["data"]["edited_at"])
        self.assertEqual(self.patch(f"/api/replies/{self.r.id}", {"body": ""}).status_code, 400)

    def test_delete_a_reply_and_an_answer(self):
        self.as_user(self.aline)
        self.post(f"/api/questions/{self.q.id}/accept", {"answer_id": self.a.id})
        self.assertEqual(self.client.delete(f"/api/replies/{self.r.id}").data, {"success": True})
        self.as_user(self.eric)
        self.assertEqual(self.client.delete(f"/api/answers/{self.a.id}").data, {"success": True})
        detail = self.client.get(f"/api/questions/{self.q.id}").data["data"]
        self.assertEqual((detail["answers"], detail["question"]["accepted_answer_id"]), ([], None))
        self.assertEqual(self.client.delete(f"/api/answers/{self.a.id}").status_code, 404)

    def test_a_question_others_answered_cannot_be_deleted(self):
        self.as_user(self.aline)
        response = self.client.delete(f"/api/questions/{self.q.id}")
        self.assertEqual(response.status_code, 409)
        self.assertIn("can no longer be deleted", response.data["error"])
        self.a.delete()
        self.answer(self.q, author=self.aline)  # one's own answer does not block
        self.assertEqual(self.client.delete(f"/api/questions/{self.q.id}").data, {"success": True})
        self.assertEqual((Question.objects.count(), Answer.objects.count()), (0, 0))

    def test_a_hidden_post_cannot_be_changed(self):
        Answer.objects.update(hidden=True)
        self.as_user(self.eric)
        self.assertEqual(self.patch(f"/api/answers/{self.a.id}", {"body": "<p>x</p>"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/answers/{self.a.id}").status_code, 404)
