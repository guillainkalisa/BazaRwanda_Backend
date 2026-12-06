from unittest import mock

from django.core import signing
from django.test import override_settings

from baza.api import accounts
from baza.models import AuthToken, User

from .base import ApiTest


class SignupAndLogin(ApiTest):
    def test_signup_creates_the_account_and_logs_in(self):
        response = self.post(
            "/api/auth/signup", {"name": "Keza Mutoni", "email": "Keza@Example.rw", "password": "password123"}
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["success"])
        self.assertEqual(
            response.data["user"], {"name": "Keza Mutoni", "email": "keza@example.rw", "photo": "", "isAdmin": False}
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        self.assertEqual(self.client.get("/api/auth/me").data["user_id"], response.data["user_id"])

    def test_signup_refuses_bad_input_with_a_sentence(self):
        cases = [
            ({"name": "K", "email": "k@example.rw", "password": "password123"}, 400, "Fill in all fields."),
            ({"name": "Keza", "email": "not-an-email", "password": "password123"}, 400, "Write a valid email address."),
            (
                {"name": "Keza", "email": "k@example.rw", "password": "short"},
                400,
                "Choose a password of at least 8 characters.",
            ),
            (
                {"name": "Keza", "email": "ALINE@example.rw", "password": "password123"},
                409,
                "An account with this email already exists.",
            ),
        ]
        for body, code, error in cases:
            response = self.post("/api/auth/signup", body)
            self.assertEqual((response.status_code, response.data["error"]), (code, error))
            self.assertFalse(response.data["success"])

    def test_login_answers_the_session_the_frontend_stores(self):
        response = self.post("/api/auth/login", {"email": " Aline@example.rw ", "password": "password123"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"success", "message", "token", "refreshToken", "user_id", "user"})
        self.assertEqual(response.data["user_id"], self.aline.id)

    def test_wrong_password_and_unknown_email_get_the_same_answer(self):
        for email, password in [("aline@example.rw", "wrong-password"), ("nobody@example.rw", "password123")]:
            response = self.post("/api/auth/login", {"email": email, "password": password})
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.data, {"success": False, "error": "The email or password is not correct."})

    def test_google_only_account_is_pointed_to_the_google_button(self):
        User.objects.create_user(email="g@example.rw", name="G", google_sub="123")
        response = self.post("/api/auth/login", {"email": "g@example.rw", "password": "anything123"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["authMethod"], "google")

    def test_moderator_is_told_so(self):
        response = self.post("/api/auth/login", {"email": "mod@example.rw", "password": "password123"})
        self.assertTrue(response.data["user"]["isAdmin"])

    def test_logout_ends_the_session_for_real(self):
        token = self.post("/api/auth/login", {"email": "aline@example.rw", "password": "password123"}).data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.post("/api/auth/logout").data, {"success": True})
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_unknown_or_expired_token_is_a_401_even_on_public_pages(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        response = self.client.get("/api/categories")
        self.assertEqual(response.status_code, 401)
        self.assertIn("session has ended", response.data["error"])

        key = AuthToken.issue(self.aline)
        AuthToken.objects.update(expires_at="2020-01-01T00:00:00Z")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
        self.assertEqual(self.client.get("/api/categories").status_code, 401)

    def test_the_token_itself_is_not_stored(self):
        key = AuthToken.issue(self.aline)
        self.assertFalse(AuthToken.objects.filter(key_hash=key).exists())
        self.assertEqual(len(AuthToken.objects.get().key_hash), 64)

    def test_too_many_login_attempts_are_slowed_down(self):
        codes = [
            self.post("/api/auth/login", {"email": "aline@example.rw", "password": "nope"}).status_code
            for _ in range(12)
        ]
        self.assertEqual(codes[:10], [401] * 10)
        self.assertEqual(codes[10:], [429, 429])


class Profiles(ApiTest):
    def test_profile_is_public_and_never_shows_the_email(self):
        question = self.question()
        self.answer(question, author=self.eric)
        response = self.client.get(f"/api/users/{self.eric.id}")
        self.assertEqual(response.status_code, 200)
        user = response.data["data"]["user"]
        self.assertEqual(user["verification"], {"type": "professional", "label": "Accountant"})
        self.assertNotIn("email", user)
        self.assertNotIn("eric@example.rw", str(response.data))
        self.assertEqual(response.data["data"]["answers"][0]["question_id"], question.id)
        self.assertEqual(self.client.get("/api/users/99999").status_code, 404)

    def test_someone_can_change_their_own_name_bio_and_website(self):
        self.assertEqual(self.client.patch("/api/users/me", {"name": "X Y"}, format="json").status_code, 401)
        self.as_user(self.aline)
        response = self.client.patch(
            "/api/users/me", {"name": " Aline U. ", "bio": "Shop owner", "website": "example.rw"}, format="json"
        )
        self.assertEqual(response.data["data"]["user"]["name"], "Aline U.")
        self.aline.refresh_from_db()
        self.assertEqual((self.aline.bio, self.aline.website), ("Shop owner", "example.rw"))
        self.assertEqual(
            self.client.patch("/api/users/me", {"name": "A"}, format="json").data, {"error": "Write your name."}
        )


@override_settings(
    GOOGLE_CLIENT_ID="client-id", GOOGLE_CLIENT_SECRET="secret", FRONTEND_ORIGINS=["https://bazarwanda.example"]
)
class GoogleSignIn(ApiTest):
    def callback(self, profile):
        state = signing.dumps("google", salt=accounts.STATE_SALT)
        answers = [{"access_token": "at"}, profile]
        with mock.patch.object(accounts, "_fetch_json", side_effect=answers):
            return self.client.get("/api/auth/google/callback", {"state": state, "code": "abc"})

    def test_start_sends_the_person_to_google(self):
        response = self.client.get("/api/auth/google")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://accounts.google.com/"))
        self.assertIn("client_id=client-id", response["Location"])

    def test_a_new_person_gets_an_account_and_the_session_goes_only_to_our_site(self):
        response = self.callback(
            {"sub": "g-1", "email": "New@Example.rw", "email_verified": True, "name": "New Person"}
        )
        page = response.content.decode()
        user = User.objects.get(email="new@example.rw")
        self.assertEqual((user.name, user.google_sub, user.has_usable_password()), ("New Person", "g-1", False))
        self.assertIn('"target": "https://bazarwanda.example"', page)
        self.assertIn('"token"', page)
        self.assertNotIn('"*"', page)

    def test_an_existing_email_is_linked_not_duplicated(self):
        self.callback({"sub": "g-2", "email": "aline@example.rw", "email_verified": True, "name": "Someone Else"})
        self.aline.refresh_from_db()
        self.assertEqual((self.aline.google_sub, self.aline.name), ("g-2", "Aline Uwase"))
        self.assertEqual(User.objects.filter(email="aline@example.rw").count(), 1)

    def test_unverified_email_or_a_forged_state_is_refused(self):
        page = self.callback({"sub": "g-3", "email": "x@example.rw", "email_verified": False}).content.decode()
        self.assertIn("did not work", page)
        self.assertFalse(User.objects.filter(email="x@example.rw").exists())
        forged = self.client.get("/api/auth/google/callback", {"state": "forged", "code": "abc"}).content.decode()
        self.assertIn("did not work", forged)

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_without_google_keys_the_popup_says_so(self):
        self.assertIn("not set up", self.client.get("/api/auth/google").content.decode())
