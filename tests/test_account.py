import base64

from baza.models import Answer, AuthToken, Notification, Question, User

from .base import ApiTest

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60


def data_url(content, kind="image/png"):
    return f"data:{kind};base64,{base64.b64encode(content).decode()}"


class Password(ApiTest):
    def test_change_needs_the_current_password_and_logs_other_devices_out(self):
        other_device = AuthToken.issue(self.aline)
        self.as_user(self.aline)
        wrong = self.post("/api/users/me/password", {"current_password": "nope", "new_password": "new-password-1"})
        self.assertEqual((wrong.status_code, wrong.data), (403, {"error": "The current password is not correct."}))
        short = self.post("/api/users/me/password", {"current_password": "password123", "new_password": "short"})
        self.assertEqual(short.status_code, 400)

        done = self.post(
            "/api/users/me/password", {"current_password": "password123", "new_password": "new-password-1"}
        )
        self.assertEqual(done.data, {"success": True})
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)  # this device stays
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {other_device}")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.client.credentials()
        self.assertEqual(
            self.post("/api/auth/login", {"email": "aline@example.rw", "password": "password123"}).status_code, 401
        )
        self.assertEqual(
            self.post("/api/auth/login", {"email": "aline@example.rw", "password": "new-password-1"}).status_code, 200
        )

    def test_a_google_account_can_choose_its_first_password(self):
        google = User.objects.create_user(email="g@example.rw", name="G", google_sub="1")
        self.as_user(google)
        self.assertFalse(self.client.get("/api/auth/me").data["hasPassword"])
        self.assertEqual(
            self.post("/api/users/me/password", {"new_password": "first-password"}).data, {"success": True}
        )
        self.assertTrue(self.client.get("/api/auth/me").data["hasPassword"])

    def test_visitors_are_refused(self):
        for path in ["/api/users/me/password", "/api/users/me/email", "/api/users/me/delete"]:
            self.assertEqual(self.post(path, {}).status_code, 401)
        self.assertEqual(self.client.put("/api/users/me/photo", {}, format="json").status_code, 401)


class Email(ApiTest):
    def test_change_email(self):
        self.as_user(self.aline)
        self.assertEqual(
            self.post("/api/users/me/email", {"email": "new@example.rw", "password": "wrong"}).status_code, 403
        )
        self.assertEqual(
            self.post("/api/users/me/email", {"email": "nonsense", "password": "password123"}).status_code, 400
        )
        taken = self.post("/api/users/me/email", {"email": "ERIC@example.rw", "password": "password123"})
        self.assertEqual(
            (taken.status_code, taken.data), (409, {"error": "An account with this email already exists."})
        )
        done = self.post("/api/users/me/email", {"email": " New@Example.rw ", "password": "password123"})
        self.assertEqual(done.data, {"data": {"email": "new@example.rw"}})
        self.client.credentials()
        self.assertEqual(
            self.post("/api/auth/login", {"email": "new@example.rw", "password": "password123"}).status_code, 200
        )


class Photo(ApiTest):
    def put(self, image):
        return self.client.put("/api/users/me/photo", {"image": image}, format="json")

    def test_upload_show_replace_and_remove(self):
        self.as_user(self.aline)
        path = self.put(data_url(PNG)).data["data"]["photo"]
        self.assertTrue(path.startswith(f"/api/users/{self.aline.id}/photo?v="))
        self.assertEqual(self.client.get("/api/auth/me").data["user"]["photo"], path)

        self.client.credentials()  # everyone can see it
        shown = self.client.get(path)
        self.assertEqual((shown.status_code, shown["Content-Type"], shown.content), (200, "image/png", PNG))
        self.assertIn("immutable", shown["Cache-Control"])
        self.assertEqual(self.client.get(f"/api/users/{self.aline.id}").data["data"]["user"]["photo"], path)

        self.as_user(self.aline)
        self.put(data_url(JPEG, "image/jpeg"))
        self.assertEqual(self.client.get(f"/api/users/{self.aline.id}/photo")["Content-Type"], "image/jpeg")
        self.assertEqual(self.client.delete("/api/users/me/photo").data, {"data": {"photo": ""}})
        self.assertEqual(self.client.get(f"/api/users/{self.aline.id}/photo").status_code, 404)

    def test_only_real_small_images_are_accepted(self):
        self.as_user(self.aline)
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        self.assertEqual(self.put(data_url(svg, "image/png")).data, {"error": "Use a JPEG, PNG or WebP photo."})
        self.assertEqual(self.put("not base64 at all !!!").data, {"error": "This is not a photo we can read."})
        self.assertEqual(self.put(data_url(PNG + b"\x00" * 300_000)).data, {"error": "This photo is too large."})
        self.assertEqual(self.client.get(f"/api/users/{self.aline.id}/photo").status_code, 404)


class ClosingTheAccount(ApiTest):
    def test_the_person_goes_and_what_they_wrote_stays_without_a_name(self):
        question = self.question(author=self.aline)
        self.answer(question, author=self.eric)
        mine = self.answer(self.question(author=self.eric, title="Other"), author=self.aline)
        self.ids.followers.add(self.aline)
        Notification.objects.create(user=self.aline, type="answer", actor=self.eric, question=question)
        Notification.objects.create(user=self.eric, type="answer", actor=self.aline, question=mine.question)

        self.as_user(self.aline)
        self.assertEqual(self.post("/api/users/me/delete", {"password": "wrong"}).status_code, 403)
        self.assertEqual(self.post("/api/users/me/delete", {"password": "password123"}).data, {"success": True})
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        self.client.credentials()
        self.assertEqual(
            self.post("/api/auth/login", {"email": "aline@example.rw", "password": "password123"}).status_code, 401
        )
        self.assertEqual(self.client.get(f"/api/users/{self.aline.id}").status_code, 404)
        self.assertEqual((Question.objects.count(), Answer.objects.count()), (2, 2))

        shown = self.client.get(f"/api/questions/{question.id}").data["data"]
        self.assertEqual((shown["question"]["author"], shown["question"]["author_id"]), ("", None))
        self.assertEqual(len(shown["answers"]), 1)
        other = self.client.get(f"/api/questions/{mine.question_id}").data["data"]["answers"][0]
        self.assertEqual((other["author"], other["author_id"]), ("", None))
        self.assertNotIn("aline", str(shown).lower() + str(other).lower())

        self.assertFalse(Notification.objects.filter(user=self.aline).exists())
        self.assertFalse(self.ids.followers.exists())
        self.as_user(self.eric)
        self.assertIsNone(self.client.get("/api/notifications").data["notifications"][0]["actor"])

        # The address is free again.
        self.client.credentials()
        again = self.post(
            "/api/auth/signup", {"name": "Aline Again", "email": "aline@example.rw", "password": "password123"}
        )
        self.assertEqual(again.status_code, 201)
