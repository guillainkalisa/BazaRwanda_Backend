"""Asking a verified person to answer, and asking writers whether an old answer still holds."""

from datetime import timedelta

from django.utils import timezone

from baza.models import Notification, User

from .base import ApiTest


class AskAnExpertTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.asked = self.question(author=self.aline, category=self.taxes)
        self.desk = User.objects.create_user(
            email="desk@example.rw", name="RRA Desk", verification_type="institution", verification_label="RRA"
        )
        self.base = f"/api/questions/{self.asked.id}"

    def ask(self, person_id):
        return self.post(f"{self.base}/requests", {"user_id": person_id})

    def test_the_asker_sees_verified_people_with_the_most_active_in_the_topic_first(self):
        self.answer(self.question(category=self.taxes, title="Another tax question"), author=self.eric)
        self.assertEqual(self.client.get(f"{self.base}/experts").status_code, 401)
        self.as_user(self.eric)
        self.assertEqual(self.client.get(f"{self.base}/experts").status_code, 403)

        self.as_user(self.aline)
        data = self.client.get(f"{self.base}/experts").data["data"]
        self.assertEqual([person["name"] for person in data["experts"]], ["Eric Habimana", "RRA Desk"])
        self.assertEqual(data["experts"][0]["answers_in_topic"], 1)
        self.assertEqual(data["experts"][0]["verification"], {"type": "professional", "label": "Accountant"})
        self.assertNotIn("email", data["experts"][0])
        self.assertEqual((data["requested"], data["remaining"]), ([], 3))

    def test_asking_tells_the_person_once(self):
        self.as_user(self.aline)
        self.assertEqual(self.ask(self.eric.id).data, {"data": {"requested": [self.eric.id], "remaining": 2}})
        self.assertEqual(self.ask(self.eric.id).data["data"]["remaining"], 2)
        told = list(Notification.objects.values_list("user_id", "type", "actor_id", "question_id"))
        self.assertEqual(told, [(self.eric.id, "request", self.aline.id, self.asked.id)])
        self.assertEqual(self.client.get(f"{self.base}/experts").data["data"]["requested"], [self.eric.id])

    def test_who_can_be_asked(self):
        self.as_user(self.eric)
        self.assertEqual(self.ask(self.desk.id).status_code, 403)  # not his question
        self.as_user(self.aline)
        self.assertEqual(self.ask(self.moderator.id).status_code, 404)  # not verified
        self.assertEqual(self.ask(self.aline.id).status_code, 404)
        self.assertEqual(self.ask("x").status_code, 404)
        self.answer(self.asked, author=self.eric)
        self.assertEqual(self.ask(self.eric.id).status_code, 409)  # already answered
        names = [p["name"] for p in self.client.get(f"{self.base}/experts").data["data"]["experts"]]
        self.assertEqual(names, ["RRA Desk"])

    def test_at_most_three_people_per_question(self):
        people = [
            User.objects.create_user(email=f"pro{n}@example.rw", name=f"Pro {n}", verification_type="professional")
            for n in range(4)
        ]
        self.as_user(self.aline)
        for person in people[:3]:
            self.assertEqual(self.ask(person.id).status_code, 200)
        refused = self.ask(people[3].id)
        self.assertEqual(
            (refused.status_code, refused.data), (400, {"error": "You can ask 3 people for one question."})
        )
        self.assertEqual(Notification.objects.filter(type="request").count(), 3)


class AskAgainTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.asked = self.question(author=self.aline)
        self.long_ago = timezone.now() - timedelta(days=400)
        self.old = self.answer(self.asked, author=self.eric, created_at=self.long_ago)

    def rechecks(self):
        self.as_user(self.eric)
        items = self.client.get("/api/notifications").data["notifications"]
        return [item for item in items if item["type"] == "recheck"]

    def test_the_writer_of_an_old_answer_is_asked_once_a_year(self):
        asked = self.rechecks()
        self.assertEqual(len(asked), 1)
        self.assertEqual((asked[0]["question_id"], asked[0]["actor"]), (self.asked.id, None))
        self.assertEqual(len(self.rechecks()), 1)  # looking again does not ask again

        self.old.refresh_from_db()
        self.old.recheck_asked_at = self.long_ago
        self.old.save()
        self.assertEqual(len(self.rechecks()), 2)

    def test_fresh_answers_are_left_alone(self):
        self.old.last_confirmed_at = timezone.now() - timedelta(days=30)  # a reader confirmed it
        self.old.save()
        self.answer(self.question(title="Edited"), author=self.eric, created_at=self.long_ago, edited_at=timezone.now())
        self.answer(self.question(title="New"), author=self.eric)
        self.answer(self.question(title="Hidden"), author=self.eric, created_at=self.long_ago, hidden=True)
        self.answer(self.question(title="Someone else"), author=self.moderator, created_at=self.long_ago)
        self.assertEqual(self.rechecks(), [])

    def test_a_few_at_a_time(self):
        for number in range(5):
            self.answer(self.question(title=f"Old {number}"), author=self.eric, created_at=self.long_ago)
        self.assertEqual(len(self.rechecks()), 3)
        self.assertEqual(len(self.rechecks()), 6)

    def test_the_writer_says_it_is_still_correct(self):
        path = f"/api/answers/{self.old.id}/still-correct"
        self.assertEqual(self.post(path).status_code, 401)
        self.as_user(self.aline)
        self.assertEqual(self.post(path).status_code, 403)
        self.as_user(self.eric)
        done = self.post(path)
        self.assertEqual(done.status_code, 200)
        answer = self.client.get(f"/api/questions/{self.asked.id}").data["data"]["answers"][0]
        self.assertEqual(answer["author_confirmed_at"], done.data["data"]["author_confirmed_at"])
        self.assertIsNotNone(answer["author_confirmed_at"])
        self.assertEqual(self.rechecks(), [])  # no longer old

    def test_it_can_be_switched_off(self):
        self.as_user(self.eric)
        self.client.put("/api/users/me/notifications", {"choices": {"recheck": False}}, format="json")
        self.assertEqual(self.rechecks(), [])
