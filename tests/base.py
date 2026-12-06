"""What every API test starts from: a few people, a topic, and helpers to act as someone."""

from django.core.cache import cache
from rest_framework.test import APITestCase

from baza.models import Answer, AuthToken, Category, Question, User


class ApiTest(APITestCase):
    def setUp(self):
        cache.clear()  # request limits are counted in the cache
        self.aline = User.objects.create_user(email="aline@example.rw", password="password123", name="Aline Uwase")
        self.eric = User.objects.create_user(
            email="eric@example.rw",
            password="password123",
            name="Eric Habimana",
            verification_type="professional",
            verification_label="Accountant",
        )
        self.moderator = User.objects.create_user(
            email="mod@example.rw", password="password123", name="Mod", is_moderator=True
        )
        self.ids = Category.objects.create(name="IDs & Documents", position=1)
        self.taxes = Category.objects.create(name="Business & Taxes", position=2)

    def as_user(self, user):
        """Later requests carry this person's token. `None` goes back to being a visitor."""
        if user is None:
            self.client.credentials()
        else:
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AuthToken.issue(user)}")
        return self

    def post(self, path, body=None):
        return self.client.post(path, body or {}, format="json")

    def question(self, author=None, category=None, title="How do I replace a lost national ID?", **fields):
        return Question.objects.create(
            author=author or self.aline, category=category or self.ids, title=title, **fields
        )

    def answer(self, question, author=None, body="<p>Go to the sector office.</p>", **fields):
        return Answer.objects.create(question=question, author=author or self.eric, body=body, **fields)
