"""Answering, voting on answers, replying, and "Still correct"."""

from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from ..models import Answer, AnswerConfirmation, AnswerVote, Question, Reply
from ..text import clean_html, escaped, has_text
from . import presenters
from .common import as_int, login_required, notify, scoped
from .errors import Forbidden, NotFound, Problem
from .questions import cast_vote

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
    # Cleaned here as well as in the browser: other programs can call this address too.
    body = clean_html(str(request.data.get("body") or "")[:MAX_ANSWER_LENGTH])
    if not has_text(body):
        raise Problem("The answer is empty.")

    answer = Answer.objects.create(question=question, author=request.user, body=body)
    readers = {question.author_id, *question.followers.values_list("id", flat=True)}
    for reader_id in readers:
        notify(reader_id, "answer", request.user, question=question)

    created = presenters.visible_answers().prefetch_related("replies__author").get(pk=answer.pk)
    return Response(
        {"message": "Answer posted.", "data": presenters.answer_view(created)}, status=status.HTTP_201_CREATED
    )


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
