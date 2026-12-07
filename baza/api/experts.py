"""Asking a verified person (a professional or an institution) to answer one's question."""

from django.db.models import Count, Q
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from ..models import Answer, AnswerRequest, Question, User
from .common import as_int, login_required, notify, scoped
from .errors import Forbidden, NotFound, Problem

MAX_REQUESTS = 3  # people the asker may ask for one question
LISTED = 20


def _own_question(request, question_id):
    question = Question.objects.filter(pk=question_id, hidden=False).first()
    if question is None:
        raise NotFound("Question not found.")
    if question.author_id != request.user.id:
        raise Forbidden("Only the person who asked can do this.")
    return question


def _state(question):
    asked = list(question.requests.values_list("to_user_id", flat=True))
    return {"requested": asked, "remaining": max(0, MAX_REQUESTS - len(asked))}


@api_view(["GET"])
@login_required()
def experts(request, question_id):
    """Verified people the asker can ask: those who answer most in this topic first."""
    question = _own_question(request, question_id)
    answered = Answer.objects.filter(question=question, hidden=False).values_list("author_id", flat=True)
    people = (
        User.objects.filter(is_active=True)
        .exclude(verification_type="")
        .exclude(pk=request.user.pk)
        .exclude(pk__in=answered)
        .annotate(
            in_topic=Count(
                "answers",
                filter=Q(answers__hidden=False, answers__question__category_id=question.category_id),
                distinct=True,
            )
        )
        .order_by("-in_topic", "name", "id")[:LISTED]
    )
    return Response(
        {
            "data": {
                "experts": [
                    {
                        "id": person.id,
                        "name": person.name,
                        "photo": person.photo,
                        "verification": person.verification,
                        "answers_in_topic": person.in_topic,
                    }
                    for person in people
                ],
                **_state(question),
            }
        }
    )


@api_view(["POST"])
@login_required()
@throttle_classes([scoped("write")])
def request_answer(request, question_id):
    question = _own_question(request, question_id)
    person = (
        User.objects.filter(pk=as_int(request.data.get("user_id")), is_active=True)
        .exclude(verification_type="")
        .first()
    )
    if person is None or person.id == request.user.id:
        raise NotFound("This person cannot be asked.")
    if Answer.objects.filter(question=question, author=person, hidden=False).exists():
        raise Problem("This person has already answered.", 409)
    if not question.requests.filter(to_user=person).exists():
        if question.requests.count() >= MAX_REQUESTS:
            raise Problem(f"You can ask {MAX_REQUESTS} people for one question.")
        AnswerRequest.objects.create(question=question, to_user=person, from_user=request.user)
        notify(person.id, "request", request.user, question=question)
    return Response({"data": _state(question)})
