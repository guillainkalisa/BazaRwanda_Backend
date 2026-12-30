"""Turns database rows into the JSON the frontend reads (docs/api-contract.md).
Views fetch; these functions only shape."""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from ..models import Answer, Question

TRENDING_DAYS = 14
TRENDING_ACTIVITY = 4  # upvotes + answers


def iso(moment):
    return moment.isoformat().replace("+00:00", "Z") if moment else None


# ---- Querysets with the counts the presenters need --------------------------


def visible_questions():
    return (
        Question.objects.filter(hidden=False)
        .select_related("author", "category", "duplicate_of")
        .annotate(
            up=Count("votes", filter=Q(votes__value=1), distinct=True),
            down=Count("votes", filter=Q(votes__value=-1), distinct=True),
            answer_count=Count("answers", filter=Q(answers__hidden=False), distinct=True),
            me_too_count=Count("me_too", distinct=True),
        )
    )


def visible_answers():
    return (
        Answer.objects.filter(hidden=False, question__hidden=False)
        .select_related("author", "question")
        .annotate(
            up=Count("votes", filter=Q(votes__value=1), distinct=True),
            down=Count("votes", filter=Q(votes__value=-1), distinct=True),
            confirmation_count=Count("confirmations", distinct=True),
        )
    )


# ---- Shapes -----------------------------------------------------------------


def public_id(user):
    """The id to link a name to its profile. A closed account has no profile."""
    return user.id if user.is_active else None


def question_status(question):
    if question.answer_count == 0:
        return "Unresolved"
    recent = question.created_at >= timezone.now() - timedelta(days=TRENDING_DAYS)
    return "Trending" if recent and question.up + question.answer_count >= TRENDING_ACTIVITY else "Active"


def duplicate_view(question):
    """The earlier question a moderator linked this one to, if it can still be read."""
    original = question.duplicate_of
    if original is None or original.hidden:
        return None
    return {"id": original.id, "slug": original.slug, "title": original.title}


def question_summary(question):
    """`question` comes from visible_questions()."""
    author = question.author
    return {
        "id": question.id,
        "slug": question.slug,
        "title": question.title,
        "body": question.body,
        "language": question.language or None,
        "category_id": question.category_id,
        "category": question.category.name,
        "category_names": question.category.names,
        "author": author.name,
        "author_id": public_id(author),
        "author_photo": author.photo,
        "author_verification": author.verification,
        "isVerified": bool(author.verification_type),
        "created_at": iso(question.created_at),
        "edited_at": iso(question.edited_at),
        "status": question_status(question),
        "upvotes": question.up,
        "answers": question.answer_count,
        "me_too": question.me_too_count,
        "accepted_answer_id": question.accepted_answer_id,
        "duplicate_of": duplicate_view(question),
    }


def reply_view(reply):
    return {
        "id": reply.id,
        "author": reply.author.name,
        "author_id": public_id(reply.author),
        "body": reply.body,
        "created_at": iso(reply.created_at),
        "edited_at": iso(reply.edited_at),
    }


def answer_view(answer, mine=None):
    """`answer` comes from visible_answers(). `mine` holds what the current user did:
    `{"up": {ids}, "down": {ids}, "confirmed": {ids}, "user_id": id}`."""
    mine = mine or {}
    author = answer.author
    # What readers found missing is for the writer alone, and carries no names.
    for_writer = {}
    if mine.get("user_id") == author.id:
        for_writer["feedback"] = [
            {"text": item.text, "created_at": iso(item.created_at)} for item in answer.feedback.all()[:20]
        ]
    return {
        **for_writer,
        "id": answer.id,
        "question_id": answer.question_id,
        "author": author.name,
        "author_id": public_id(author),
        "author_photo": author.photo,
        "author_verification": author.verification,
        "isOfficial": author.verification_type == "institution",
        "body": answer.body,
        "district": answer.district or None,
        "created_at": iso(answer.created_at),
        "edited_at": iso(answer.edited_at),
        "upvotes": answer.up,
        "downvotes": answer.down,
        "isUpvoted": answer.id in mine.get("up", ()),
        "isDownvoted": answer.id in mine.get("down", ()),
        "confirmations": answer.confirmation_count,
        "isConfirmed": answer.id in mine.get("confirmed", ()),
        "last_confirmed_at": iso(answer.last_confirmed_at),
        "author_confirmed_at": iso(answer.author_confirmed_at),
        "replies": [reply_view(reply) for reply in answer.replies.all()],
    }


def session(user, token):
    """The answer to a successful login, sign-up or Google sign-in."""
    return {
        "success": True,
        "message": "Login successful",
        "token": token,
        "refreshToken": "",
        "user_id": user.id,
        "user": {"name": user.name, "email": user.email, "photo": user.photo, "isAdmin": user.is_moderator},
    }


def public_user(user):
    """A profile as everyone sees it. No email address."""
    return {
        "id": user.id,
        "name": user.name,
        "bio": user.bio,
        "photo": user.photo,
        "website": user.website,
        "created_at": iso(user.created_at),
        "verification": user.verification,
    }


def notification_view(item):
    return {
        "id": item.id,
        "type": item.type,
        "actor": (item.actor.name or None) if item.actor else None,
        "question_id": item.question_id,
        "question_title": item.question.title if item.question else "",
        "topic": item.category.name if item.category else None,
        "topic_names": item.category.names if item.category else None,
        "created_at": iso(item.created_at),
        "read": item.read,
    }
