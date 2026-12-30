"""Everything Baza Rwanda stores. One file, in the order a reader meets the ideas:
people, topics, questions, answers, then what happens around them."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from . import districts

SLUG_LENGTH = 60  # of a question's title inside its address

# ---- People -----------------------------------------------------------------


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email).lower(), **fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()  # accounts created with Google have no password
        user.save()
        return user

    def create_superuser(self, email, password, **fields):
        fields.update(is_staff=True, is_superuser=True, is_moderator=True)
        return self.create_user(email, password, **fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Verification(models.TextChoices):
        NONE = "", "No badge"
        INSTITUTION = "institution", "Institution (Official)"
        PROFESSIONAL = "professional", "Verified professional"

    email = models.EmailField(unique=True)
    name = models.CharField(max_length=80)
    bio = models.CharField(max_length=200, blank=True)
    website = models.CharField(max_length=120, blank=True)
    photo = models.CharField(
        max_length=500, blank=True, help_text="A web address (Google) or the path of the uploaded photo."
    )
    google_sub = models.CharField(max_length=64, blank=True, db_index=True, help_text="Google's id for this person.")
    muted_notifications = models.JSONField(
        default=list, blank=True, help_text="The kinds of notification this person switched off."
    )

    is_moderator = models.BooleanField(default=False, help_text="May review reports and hide posts.")
    verification_type = models.CharField(max_length=20, choices=Verification.choices, blank=True, default="")
    verification_label = models.CharField(
        max_length=60, blank=True, help_text='Shown on the badge of a professional, e.g. "Accountant".'
    )

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False, help_text="May open this admin site.")
    created_at = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    def __str__(self):
        return f"{self.name} <{self.email}>"

    @property
    def verification(self):
        """What the frontend draws a badge from, or None."""
        if not self.verification_type:
            return None
        return {"type": self.verification_type, "label": self.verification_label}


class UserPhoto(models.Model):
    """An uploaded profile photo. Small (the browser shrinks it first), so it is kept in the
    database: nothing to lose on a host without a permanent disk, nothing extra to back up."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="uploaded_photo")
    content = models.BinaryField()
    content_type = models.CharField(max_length=20)
    updated_at = models.DateTimeField(default=timezone.now)


class AuthToken(models.Model):
    """One login on one device. Only a fingerprint of the token is stored, so a copy of
    the database cannot be used to log in as someone."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tokens")
    key_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()

    @staticmethod
    def fingerprint(key):
        return hashlib.sha256(key.encode()).hexdigest()

    @classmethod
    def issue(cls, user):
        """Returns the token text. It is shown once and cannot be read back."""
        key = secrets.token_urlsafe(40)
        cls.objects.create(
            user=user,
            key_hash=cls.fingerprint(key),
            expires_at=timezone.now() + timedelta(days=settings.SESSION_TOKEN_DAYS),
        )
        return key


# ---- Topics -----------------------------------------------------------------


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True, help_text="In English.")
    name_rw = models.CharField("name in Kinyarwanda", max_length=80, blank=True)
    name_fr = models.CharField("name in French", max_length=80, blank=True)
    description = models.CharField(max_length=200, blank=True, help_text="In English.")
    description_rw = models.CharField("description in Kinyarwanda", max_length=200, blank=True)
    description_fr = models.CharField("description in French", max_length=200, blank=True)
    position = models.PositiveIntegerField(default=0, help_text="Order in the list of topics.")
    followers = models.ManyToManyField(User, related_name="followed_categories", blank=True)

    class Meta:
        ordering = ["position", "id"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    @property
    def names(self):
        """The name in every language of the site; English where a translation is missing."""
        return {"rw": self.name_rw or self.name, "en": self.name, "fr": self.name_fr or self.name}

    @property
    def descriptions(self):
        english = self.description
        return {"rw": self.description_rw or english, "en": english, "fr": self.description_fr or english}


class Tag(models.Model):
    name = models.CharField(max_length=40, unique=True)

    def __str__(self):
        return self.name


# ---- Questions and answers --------------------------------------------------


class Question(models.Model):
    class Language(models.TextChoices):
        UNKNOWN = "", "Not said"
        KINYARWANDA = "rw", "Kinyarwanda"
        ENGLISH = "en", "English"
        FRENCH = "fr", "French"

    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="questions")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="questions")
    title = models.CharField(max_length=150)
    body = models.TextField(blank=True, help_text="Plain text.")
    language = models.CharField(
        max_length=2, choices=Language, default=Language.UNKNOWN, blank=True, help_text="The language it is written in."
    )
    tags = models.ManyToManyField(Tag, related_name="questions", blank=True)
    urgency = models.PositiveSmallIntegerField(default=1)
    accepted_answer = models.ForeignKey(
        "Answer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="The answer the asker marked as the solution.",
    )
    followers = models.ManyToManyField(User, related_name="followed_questions", blank=True)
    me_too = models.ManyToManyField(
        User, related_name="me_too_questions", blank=True, help_text='People who said "I have this question too".'
    )
    duplicate_of = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="duplicates",
        help_text="The question that already answers this one, chosen by a moderator.",
    )
    hidden = models.BooleanField(default=False, db_index=True, help_text="Hidden by a moderator.")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    edited_at = models.DateTimeField(null=True, blank=True, help_text="When the writer last changed it.")

    def __str__(self):
        return self.title

    @property
    def slug(self):
        """The title as it appears in the address of the question. May be empty."""
        return slugify(self.title)[:SLUG_LENGTH].strip("-")


class Answer(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="answers")
    body = models.TextField(help_text="Cleaned HTML.")
    district = models.CharField(
        max_length=20, choices=districts.CHOICES, blank=True, default="", help_text="Where the writer did it."
    )
    hidden = models.BooleanField(default=False, db_index=True, help_text="Hidden by a moderator.")
    last_confirmed_at = models.DateTimeField(null=True, blank=True)
    author_confirmed_at = models.DateTimeField(
        null=True, blank=True, help_text="When the writer last said it is still correct."
    )
    recheck_asked_at = models.DateTimeField(
        null=True, blank=True, help_text="When the writer was last asked whether it is still correct."
    )
    created_at = models.DateTimeField(default=timezone.now)
    edited_at = models.DateTimeField(null=True, blank=True, help_text="When the writer last changed it.")

    def __str__(self):
        return f"Answer {self.pk} to: {self.question.title}"


class Reply(models.Model):
    answer = models.ForeignKey(Answer, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="replies")
    body = models.CharField(max_length=500, help_text="Plain text.")
    created_at = models.DateTimeField(default=timezone.now)
    edited_at = models.DateTimeField(null=True, blank=True, help_text="When the writer last changed it.")

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name_plural = "replies"


class AnswerRequest(models.Model):
    """The asker asked a verified person to answer their question."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="requests")
    to_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="answer_requests")
    from_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["question", "to_user"], name="one_request_per_person")]


class AnswerFeedback(models.Model):
    """What a reader found missing in an answer. Only its writer reads it, without a name."""

    answer = models.ForeignKey(Answer, on_delete=models.CASCADE, related_name="feedback")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=300, help_text="Plain text.")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "answer feedback"
        constraints = [models.UniqueConstraint(fields=["answer", "user"], name="one_feedback_per_answer")]


class Vote(models.Model):
    """Useful (+1) or not useful (-1). One per person and per post."""

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    value = models.SmallIntegerField()

    class Meta:
        abstract = True


class QuestionVote(Vote):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="votes")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["question", "user"], name="one_vote_per_question")]


class AnswerVote(Vote):
    answer = models.ForeignKey(Answer, on_delete=models.CASCADE, related_name="votes")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["answer", "user"], name="one_vote_per_answer")]


class AnswerConfirmation(models.Model):
    """ "Still correct": a reader did the procedure recently and it still works this way."""

    answer = models.ForeignKey(Answer, on_delete=models.CASCADE, related_name="confirmations")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["answer", "user"], name="one_confirmation_per_answer")]


# ---- Trust ------------------------------------------------------------------


class Report(models.Model):
    class Reason(models.TextChoices):
        WRONG = "wrong", "Wrong or out of date"
        SCAM = "scam", "Scam or asks for money"
        PRIVATE = "private", "Private information"
        ABUSE = "abuse", "Insulting or hateful"
        SPAM = "spam", "Advert or spam"
        OTHER = "other", "Something else"

    class Outcome(models.TextChoices):
        OPEN = "", "Waiting for a moderator"
        KEEP = "keep", "Kept"
        HIDE = "hide", "Hidden"

    # A report is about a question or about an answer: exactly one of the two is set.
    question = models.ForeignKey(Question, null=True, blank=True, on_delete=models.CASCADE, related_name="reports")
    answer = models.ForeignKey(Answer, null=True, blank=True, on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reports")
    reason = models.CharField(max_length=10, choices=Reason.choices)
    details = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    resolved_action = models.CharField(max_length=10, choices=Outcome.choices, blank=True, default="", db_index=True)
    resolved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(question__isnull=False, answer__isnull=True)
                | models.Q(question__isnull=True, answer__isnull=False),
                name="report_has_one_target",
            )
        ]

    @property
    def target_type(self):
        return "question" if self.question_id else "answer"

    @property
    def target(self):
        return self.question if self.question_id else self.answer


# ---- Community loop ---------------------------------------------------------


class Notification(models.Model):
    class Type(models.TextChoices):
        ANSWER = "answer", "Someone answered"
        REPLY = "reply", "Someone replied to your answer"
        ACCEPTED = "accepted", "Your answer solved it"
        CONFIRMED = "confirmed", "Your answer is still correct"
        QUESTION = "question", "New question in a topic you follow"
        FEEDBACK = "feedback", "A reader said what is missing in your answer"
        REQUEST = "request", "Someone asked you to answer their question"
        RECHECK = "recheck", "Is your old answer still correct?"
        HIDDEN = "hidden", "A moderator hid your post"
        DUPLICATE = "duplicate", "A moderator linked your question to an earlier one"

    # What a person may switch off. What a moderator did is always told.
    CHOOSABLE = ("answer", "reply", "accepted", "confirmed", "feedback", "request", "recheck", "question")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=12, choices=Type.choices)
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    question = models.ForeignKey(Question, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["user", "-created_at"])]
