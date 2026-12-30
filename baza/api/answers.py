"""Answering, voting on answers, replying, and "Still correct"."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from ..districts import CODES as DISTRICTS
from ..models import Answer, AnswerConfirmation, AnswerFeedback, AnswerVote, Question, Reply
from ..text import clean_html, escaped, has_text, plain
from . import presenters
from .common import as_int, login_required, notify, scoped
from .errors import Forbidden, NotFound, Problem
from .questions import cast_vote, own_post

MAX_ANSWER_LENGTH = 20000


def _visible_answer(answer_id):
    answer = Answer.objects.filter(pk=as_int(answer_id), hidden=False, question__hidden=False).first()
    if answer is None:
        raise NotFound("Answer not found.")
    return answer


@api_view(["POST"])
@login_required("Log in to answer.")
@throttle_classes([scoped("write")])
def create_answer(request):
    question = Question.objects.filter(pk=as_int(request.data.get("question_id")), hidden=False).first()
    if question is None:
        raise NotFound("Question not found.")
    if question.duplicate_of_id and not question.duplicate_of.hidden:
        raise Problem("This question was asked before. Answer the earlier question instead.", 409)
    body = _clean_answer(request.data.get("body"))

    answer = Answer.objects.create(question=question, author=request.user, body=body, district=_district(request.data))
    readers = {
        question.author_id,
        *question.followers.values_list("id", flat=True),
        *question.me_too.values_list("id", flat=True),
    }
    for reader_id in readers:
        notify(reader_id, "answer", request.user, question=question)

    created = presenters.visible_answers().prefetch_related("replies__author").get(pk=answer.pk)
    return Response(
        {"message": "Answer posted.", "data": presenters.answer_view(created)}, status=status.HTTP_201_CREATED
    )


def _clean_answer(raw):
    # Cleaned here as well as in the browser: other programs can call this address too.
    body = clean_html(str(raw or "")[:MAX_ANSWER_LENGTH])
    if not has_text(body):
        raise Problem("The answer is empty.")
    return body


def _district(data, current=""):
    """The district the writer names; left out, it stays as it was; empty, it is removed."""
    if "district" not in data:
        return current
    district = data["district"] or ""
    if district and (not isinstance(district, str) or district not in DISTRICTS):
        raise Problem("Choose one of the 30 districts.")
    return district


@api_view(["PATCH", "DELETE"])
@throttle_classes([scoped("write")])
def answer_detail(request, answer_id):
    """The writer changes or removes their own answer."""
    visible = Answer.objects.filter(hidden=False, question__hidden=False)
    answer = own_post(visible, answer_id, request.user, "Answer")
    if request.method == "DELETE":
        answer.delete()  # an accepted answer is un-accepted by the database (SET_NULL)
        return Response({"success": True})

    answer.body = _clean_answer(request.data.get("body"))
    answer.district = _district(request.data, current=answer.district)
    answer.edited_at = timezone.now()
    answer.save(update_fields=["body", "district", "edited_at"])
    changed = presenters.visible_answers().prefetch_related("replies__author").get(pk=answer.pk)
    return Response({"data": presenters.answer_view(changed)})


@api_view(["PATCH", "DELETE"])
@throttle_classes([scoped("write")])
def reply_detail(request, reply_id):
    """The writer changes or removes their own reply."""
    visible = Reply.objects.filter(answer__hidden=False, answer__question__hidden=False)
    reply = own_post(visible, reply_id, request.user, "Reply")
    if request.method == "DELETE":
        reply.delete()
        return Response({"success": True})

    body = escaped(request.data.get("body"), 500)
    if not body:
        raise Problem("The reply is empty.")
    reply.body = body
    reply.edited_at = timezone.now()
    reply.save(update_fields=["body", "edited_at"])
    return Response({"data": presenters.reply_view(reply)})


def _vote_on_answer(request, value):
    answer = _visible_answer(request.data.get("answerId"))
    if answer.author_id == request.user.id:
        raise Forbidden("You cannot vote on your own answer.")
    return Response({"data": cast_vote(AnswerVote, "answer", answer, request.user, value)})


@api_view(["POST"])
@login_required("Log in to vote.")
@throttle_classes([scoped("write")])
def upvote_answer(request):
    return _vote_on_answer(request, 1)


@api_view(["POST"])
@login_required("Log in to vote.")
@throttle_classes([scoped("write")])
def downvote_answer(request):
    return _vote_on_answer(request, -1)


@api_view(["POST"])
@login_required("Log in to reply.")
@throttle_classes([scoped("write")])
def create_reply(request, answer_id):
    answer = _visible_answer(answer_id)
    # Stored as text that is safe inside HTML, because the page shows replies as HTML.
    body = escaped(request.data.get("body"), 500)
    if not body:
        raise Problem("The reply is empty.")
    reply = Reply.objects.create(answer=answer, author=request.user, body=body)
    notify(answer.author_id, "reply", request.user, question=answer.question)
    return Response({"data": presenters.reply_view(reply)}, status=status.HTTP_201_CREATED)


RECHECK_AFTER = timedelta(days=365)  # the frontend warns about an answer of this age
RECHECKS_AT_ONCE = 3


def ask_again(user):
    """Asks the writer of answers that nobody touched for a year whether they are still
    correct: once a year for each answer, a few at a time. Called when the person looks at
    their notifications, so it needs no scheduled job."""
    limit = timezone.now() - RECHECK_AFTER
    never_or_before = lambda field: Q(**{f"{field}__isnull": True}) | Q(**{f"{field}__lt": limit})  # noqa: E731
    old = (
        Answer.objects.filter(author=user, hidden=False, question__hidden=False, created_at__lt=limit)
        .filter(never_or_before("edited_at"), never_or_before("last_confirmed_at"))
        .filter(never_or_before("author_confirmed_at"), never_or_before("recheck_asked_at"))
        .select_related("question")
        .order_by("created_at")[:RECHECKS_AT_ONCE]
    )
    for answer in old:
        notify(user.id, "recheck", None, question=answer.question)
        answer.recheck_asked_at = timezone.now()
        answer.save(update_fields=["recheck_asked_at"])


@api_view(["POST"])
@login_required()
@throttle_classes([scoped("write")])
def still_correct(request, answer_id):
    """The writer says their own answer is still correct today."""
    answer = _visible_answer(answer_id)
    if answer.author_id != request.user.id:
        raise Forbidden("Only the writer of the answer can do this.")
    answer.author_confirmed_at = timezone.now()
    answer.save(update_fields=["author_confirmed_at"])
    return Response({"data": {"author_confirmed_at": presenters.iso(answer.author_confirmed_at)}})


@api_view(["POST"])
@login_required("Log in to say what was missing.")
@throttle_classes([scoped("write")])
def answer_feedback(request, answer_id):
    """A reader tells the writer what was missing. Sending again replaces the first text."""
    answer = _visible_answer(answer_id)
    if answer.author_id == request.user.id:
        raise Forbidden("This is your own answer.")
    text = plain(request.data.get("text"), 300)
    if not text:
        raise Problem("Write what was missing.")
    _, created = AnswerFeedback.objects.update_or_create(
        answer=answer, user=request.user, defaults={"text": text, "created_at": timezone.now()}
    )
    if created:
        # Without a name: the writer learns what to improve, not who said it.
        notify(answer.author_id, "feedback", None, question=answer.question)
    return Response({"success": True}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@api_view(["POST"])
@login_required("Log in to confirm an answer.")
@throttle_classes([scoped("write")])
def confirm_answer(request, answer_id):
    """Pressing "Still correct" again takes the confirmation back."""
    answer = _visible_answer(answer_id)
    if answer.author_id == request.user.id:
        raise Forbidden("You cannot confirm your own answer.")

    existing = AnswerConfirmation.objects.filter(answer=answer, user=request.user).first()
    if existing:
        existing.delete()
        latest = answer.confirmations.order_by("-created_at").values_list("created_at", flat=True).first()
        answer.last_confirmed_at = latest
    else:
        AnswerConfirmation.objects.create(answer=answer, user=request.user)
        answer.last_confirmed_at = timezone.now()
        notify(answer.author_id, "confirmed", request.user, question=answer.question)
    answer.save(update_fields=["last_confirmed_at"])

    return Response(
        {
            "data": {
                "confirmations": answer.confirmations.count(),
                "isConfirmed": existing is None,
                "last_confirmed_at": presenters.iso(answer.last_confirmed_at),
            }
        }
    )
