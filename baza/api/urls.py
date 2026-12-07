"""Every address of the API, in the order of docs/api-contract.md. No trailing slashes."""

from django.urls import path

from . import account, accounts, answers, community, experts, questions

urlpatterns = [
    # Accounts
    path("auth/signup", accounts.signup),
    path("auth/login", accounts.login),
    path("auth/logout", accounts.logout),
    path("auth/me", accounts.me),
    path("auth/google", accounts.google_start),
    path("auth/google/callback", accounts.google_callback, name="google-callback"),
    # Topics
    path("categories", questions.categories),
    path("categories/<int:category_id>/follow", questions.follow_category),
    # Questions
    path("questions", questions.questions),
    path("questions/upvote", questions.upvote_question),
    path("questions/downvote", questions.downvote_question),
    path("questions/categories/<int:category_id>", questions.questions_of_category),
    path("questions/<int:question_id>", questions.question_detail),
    path("questions/similar", questions.similar_questions),
    path("questions/<int:question_id>/follow", questions.follow_question),
    path("questions/<int:question_id>/me-too", questions.me_too),
    path("questions/<int:question_id>/duplicate", questions.mark_duplicate),
    path("questions/<int:question_id>/experts", experts.experts),
    path("questions/<int:question_id>/requests", experts.request_answer),
    path("questions/<int:question_id>/accept", questions.accept_answer),
    # Answers
    path("answers", answers.create_answer),
    path("answers/upvote", answers.upvote_answer),
    path("answers/downvote", answers.downvote_answer),
    path("answers/<int:answer_id>", answers.answer_detail),
    path("answers/<int:answer_id>/replies", answers.create_reply),
    path("replies/<int:reply_id>", answers.reply_detail),
    path("answers/<int:answer_id>/confirm", answers.confirm_answer),
    path("answers/<int:answer_id>/feedback", answers.answer_feedback),
    path("answers/<int:answer_id>/still-correct", answers.still_correct),
    # People
    path("users/me", accounts.update_me),
    path("users/me/password", account.change_password),
    path("users/me/email", account.change_email),
    path("users/me/photo", account.my_photo),
    path("users/me/delete", account.delete_account),
    path("users/<int:user_id>/photo", account.photo),
    path("users/<int:user_id>", accounts.profile),
    # Notifications
    path("notifications", community.notifications),
    path("notifications/read", community.read_notifications),
    path("users/me/notifications", community.notification_choices),
    # Reports and moderation
    path("reports", community.create_report),
    path("moderation/cases", community.moderation_cases),
    path("moderation/cases/<str:target_type>/<int:target_id>", community.resolve_case),
]
