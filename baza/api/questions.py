"""Topics, the feed, one question, asking, voting, following, marking the solution."""

from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotAuthenticated
from rest_framework.response import Response

from .. import similar
from ..auth import IsModerator
from ..models import Answer, AnswerConfirmation, AnswerVote, Category, Question, QuestionVote, Tag
from ..text import plain
from . import presenters
from .common import as_int, check_rate, login_required, notify, scoped
from .errors import Forbidden, NotFound, Problem

PAGE_SIZE = 10
MAX_PAGE_SIZE = 50
MAX_TAGS = 5
LANGUAGES = [code for code in Question.Language.values if code]


# ---- Topics -----------------------------------------------------------------


@api_view(["GET"])
def categories(request):
    followed = set()
    if request.user.is_authenticated:
        followed = set(request.user.followed_categories.values_list("id", flat=True))
    return Response(
        {
            "categories": [
                {
                    "id": c.id,
                    "name": c.name,
                    "names": c.names,
                    "description": c.description,
                    "descriptions": c.descriptions,
                    "isFollowing": c.id in followed,
                }
                for c in Category.objects.all()
            ]
        }
    )


@api_view(["POST"])
@login_required("Log in to follow.")
def follow_category(request, category_id):
    category = Category.objects.filter(pk=category_id).first()
    if category is None:
        raise NotFound()
    return Response({"data": {"isFollowing": _toggle_follow(category.followers, request.user)}})


def _toggle_follow(followers, user):
    if followers.filter(pk=user.pk).exists():
        followers.remove(user)
        return False
    followers.add(user)
    return True


# ---- The feed ---------------------------------------------------------------


def _search(params):
    """One page of questions: searched, filtered and sorted here."""
    questions = presenters.visible_questions()
    topic = as_int(params.get("topic"))
    if topic:
        questions = questions.filter(category_id=topic)
    if params.get("language") in LANGUAGES:
        questions = questions.filter(language=params["language"])
    for word in plain(params.get("q"), 200).split()[:8]:
        questions = questions.filter(Q(title__icontains=word) | Q(body__icontains=word))

    sort = params.get("sort")
    if sort == "unanswered":
        questions = questions.filter(answer_count=0)
    order = {"top": ("-up", "-created_at"), "trending": ("-answer_count", "-created_at")}.get(sort, ("-created_at",))
    questions = questions.order_by(*order, "-id")

    page = max(1, as_int(params.get("page")) or 1)
    limit = min(MAX_PAGE_SIZE, max(1, as_int(params.get("limit")) or PAGE_SIZE))
    start = (page - 1) * limit
    total = questions.count()
    return {
        "questions": [presenters.question_summary(question) for question in questions[start : start + limit]],
        "total": total,
        "page": page,
        "has_more": start + limit < total,
    }


@api_view(["GET", "POST"])
def questions(request):
    if request.method == "POST":
        return _ask(request)
    # With `page`, one searched and sorted page; without it, every question (the older behaviour).
    if "page" in request.query_params:
        return Response(_search(request.query_params))
    every = presenters.visible_questions().order_by("-created_at", "-id")
    return Response({"questions": [presenters.question_summary(question) for question in every]})


@api_view(["GET"])
def questions_of_category(request, category_id):
    found = presenters.visible_questions().filter(category_id=category_id).order_by("-created_at", "-id")
    return Response({"questions": [presenters.question_summary(question) for question in found]})


# ---- Asking -----------------------------------------------------------------


def _question_fields(data, current=None):
    """Reads and checks what the ask form sends. With `current`, fields left out keep their value."""
    title = plain(data.get("title"), 150) if "title" in data or current is None else current.title
    if "category_id" in data or current is None:
        category = Category.objects.filter(pk=as_int(data.get("category_id"))).first()
    else:
        category = current.category
    if not title or category is None:
        raise Problem("A title and a topic are required.")

    names = None  # None = leave the tags as they are
    if "tags" in data or current is None:
        raw_tags = data.get("tags")
        names = []
        for raw in raw_tags if isinstance(raw_tags, list) else []:
            name = plain(raw, 40).lstrip("#").lower()
            if name and name not in names:
                names.append(name)
        if len(names) > MAX_TAGS:
            raise Problem(f"Use at most {MAX_TAGS} tags.")

    body = plain(data.get("description"), 5000) if "description" in data or current is None else current.body

    language = "" if current is None else current.language
    if data.get("language"):
        language = data["language"]
        if language not in LANGUAGES:
            raise Problem("The language must be rw, en or fr.")
    return title, category, body, language, names


def _set_tags(question, names):
    question.tags.set([Tag.objects.get_or_create(name=name)[0] for name in names])


def _ask(request):
    if not request.user.is_authenticated:
        raise NotAuthenticated("Log in to ask a question.")
    check_rate(request, "write")
    title, category, body, language, names = _question_fields(request.data)
    urgency = as_int(request.data.get("urgency_level")) or 1
    with transaction.atomic():
        # The author is the person holding the token, never a field of the request.
        question = Question.objects.create(
            author=request.user,
            category=category,
            title=title,
            body=body,
            language=language,
            urgency=min(3, max(1, urgency)),
        )
        _set_tags(question, names)
        for follower_id in category.followers.values_list("id", flat=True):
            notify(follower_id, "question", request.user, question=question, category=category)

    created = presenters.visible_questions().get(pk=question.pk)
    return Response(
        {"message": "Question posted.", "data": {"question": presenters.question_summary(created)}},
        status=status.HTTP_201_CREATED,
    )


def own_post(queryset, post_id, user, kind):
    """The visible post with this id, if `user` wrote it. Otherwise 401, 404 or 403."""
    if not user.is_authenticated:
        raise NotAuthenticated("Log in first.")
    post = queryset.filter(pk=as_int(post_id)).first()
    if post is None:
        raise NotFound(f"{kind} not found.")
    if post.author_id != user.id:
        raise Forbidden("You can only change what you wrote yourself.")
    return post


def _edit_question(request, question_id):
    question = own_post(Question.objects.filter(hidden=False), question_id, request.user, "Question")
    check_rate(request, "write")
    title, category, body, language, names = _question_fields(request.data, current=question)
    with transaction.atomic():
        question.title, question.category, question.body, question.language = title, category, body, language
        question.edited_at = timezone.now()
        question.save(update_fields=["title", "category", "body", "language", "edited_at"])
        if names is not None:
            _set_tags(question, names)
    changed = presenters.visible_questions().get(pk=question.pk)
    return Response(
        {
            "data": {
                "question": presenters.question_summary(changed),
                "tags": [{"tag_name": tag.name} for tag in changed.tags.all()],
            }
        }
    )


def _delete_question(request, question_id):
    question = own_post(Question.objects.filter(hidden=False), question_id, request.user, "Question")
    # Other people's answers would disappear with it, and their work is not the asker's to remove.
    if question.answers.exclude(author=request.user).exists():
        raise Problem("Other people have answered this question, so it can no longer be deleted.", 409)
    question.delete()
    return Response({"success": True})


# ---- One question -----------------------------------------------------------


def _visible_question(question_id):
    question = presenters.visible_questions().filter(pk=as_int(question_id)).first()
    if question is None:
        raise NotFound("Question not found.")
    return question


@api_view(["GET", "PATCH", "DELETE"])
def question_detail(request, question_id):
    if request.method == "PATCH":
        return _edit_question(request, question_id)
    if request.method == "DELETE":
        return _delete_question(request, question_id)
    question = _visible_question(question_id)
    user = request.user if request.user.is_authenticated else None

    answers = list(
        presenters.visible_answers()
        .filter(question=question)
        .prefetch_related("replies__author")
        .order_by("created_at", "id")
    )
    mine, my_vote, following = {}, 0, False
    if user:
        ids = [answer.id for answer in answers]
        votes = dict(AnswerVote.objects.filter(user=user, answer_id__in=ids).values_list("answer_id", "value"))
        mine = {
            "user_id": user.id,
            "up": {answer_id for answer_id, value in votes.items() if value == 1},
            "down": {answer_id for answer_id, value in votes.items() if value == -1},
            "confirmed": set(
                AnswerConfirmation.objects.filter(user=user, answer_id__in=ids).values_list("answer_id", flat=True)
            ),
        }
        my_vote = QuestionVote.objects.filter(user=user, question=question).values_list("value", flat=True).first() or 0
        following = question.followers.filter(pk=user.pk).exists()

    # Related: the same topic first, then the newest.
    related = (
        Question.objects.filter(hidden=False)
        .exclude(pk=question.pk)
        .annotate(
            same=Case(
                When(category_id=question.category_id, then=Value(1)), default=Value(0), output_field=IntegerField()
            )
        )
        .order_by("-same", "-created_at")[:5]
    )

    return Response(
        {
            "data": {
                "question": presenters.question_summary(question),
                "tags": [{"tag_name": tag.name} for tag in question.tags.all()],
                "answers": [presenters.answer_view(answer, mine) for answer in answers],
                "relatedQuestions": [{"id": item.id, "title": item.title, "body": item.body} for item in related],
                "pageHeaderInfo": {
                    "question_category": question.category.name,
                    "question_category_names": question.category.names,
                    "upvotes": question.up,
                    "downvotes": question.down,
                    "isUpvoted": my_vote == 1,
                    "isDownvoted": my_vote == -1,
                    "isFollowing": following,
                    "meToo": bool(user) and question.me_too.filter(pk=user.pk).exists(),
                    "me_too": question.me_too_count,
                },
            }
        }
    )


# ---- Votes (questions and answers work the same way) ------------------------


def cast_vote(vote_model, field, target, user, value):
    """Voting the same way twice removes the vote; the opposite vote replaces it."""
    existing = vote_model.objects.filter(user=user, **{field: target}).first()
    if existing and existing.value == value:
        existing.delete()
        mine = 0
    else:
        vote_model.objects.update_or_create(user=user, **{field: target}, defaults={"value": value})
        mine = value
    votes = vote_model.objects.filter(**{field: target})
    return {
        "reactions": {"upvotes": votes.filter(value=1).count(), "downvotes": votes.filter(value=-1).count()},
        "isUpvoted": mine == 1,
        "isDownvoted": mine == -1,
    }


def _vote_on_question(request, value):
    question = Question.objects.filter(pk=as_int(request.data.get("questionId")), hidden=False).first()
    if question is None:
        raise NotFound("Question not found.")
    return Response({"data": cast_vote(QuestionVote, "question", question, request.user, value)})


@api_view(["POST"])
@login_required("Log in to vote.")
@throttle_classes([scoped("write")])
def upvote_question(request):
    return _vote_on_question(request, 1)


@api_view(["POST"])
@login_required("Log in to vote.")
@throttle_classes([scoped("write")])
def downvote_question(request):
    return _vote_on_question(request, -1)


# ---- Following, and marking the answer that solved it -----------------------


@api_view(["POST"])
@login_required("Log in to follow.")
def follow_question(request, question_id):
    question = Question.objects.filter(pk=question_id, hidden=False).first()
    if question is None:
        raise NotFound("Question not found.")
    return Response({"data": {"isFollowing": _toggle_follow(question.followers, request.user)}})


@api_view(["POST"])
@login_required("Log in to say you have this question too.")
@throttle_classes([scoped("write")])
def me_too(request, question_id):
    """“I have this question too”: instead of asking again. The person is told when
    someone answers. A second call takes it back."""
    question = Question.objects.filter(pk=question_id, hidden=False).first()
    if question is None:
        raise NotFound("Question not found.")
    if question.author_id == request.user.id:
        raise Forbidden("This is your own question.")
    said = _toggle_follow(question.me_too, request.user)
    return Response({"data": {"meToo": said, "me_too": question.me_too.count()}})


@api_view(["POST"])
@login_required()
@permission_classes([IsModerator])
def mark_duplicate(request, question_id):
    """A moderator links a question to the earlier one that already answers it.
    `{"original_id": null}` removes the link."""
    question = _visible_question(question_id)
    wanted = request.data.get("original_id")
    if wanted is None:
        question.duplicate_of = None
        question.save(update_fields=["duplicate_of"])
        return Response({"data": {"duplicate_of": None}})

    original = Question.objects.filter(pk=as_int(wanted), hidden=False).first()
    if original is None:
        raise NotFound("The earlier question was not found.")
    # Links never form a chain: everything points to the question that holds the answers.
    if original.duplicate_of_id:
        original = original.duplicate_of
    if original.id == question.id or original.hidden:
        raise Problem("Choose another question: this one cannot be linked to itself.")

    changed = question.duplicate_of_id != original.id
    with transaction.atomic():
        question.duplicates.update(duplicate_of=original)
        question.duplicate_of = original
        question.save(update_fields=["duplicate_of"])
    if changed:
        notify(question.author_id, "duplicate", None, question=question)
    return Response({"data": {"duplicate_of": presenters.duplicate_view(question)}})


@api_view(["GET"])
def similar_questions(request):
    """Questions that look like the title being typed on the ask page."""
    found = similar.find(
        plain(request.query_params.get("title"), 200), exclude=as_int(request.query_params.get("exclude"))
    )
    return Response({"questions": [presenters.question_summary(question) for question in found]})


@api_view(["POST"])
@login_required()
def accept_answer(request, question_id):
    question = Question.objects.filter(pk=question_id, hidden=False).first()
    if question is None:
        raise NotFound("Question not found.")
    if question.author_id != request.user.id:
        raise Forbidden("Only the person who asked can do this.")

    answer_id = request.data.get("answer_id")
    answer = None
    if answer_id is not None:
        answer = Answer.objects.filter(pk=as_int(answer_id), question=question, hidden=False).first()
        if answer is None:
            raise Problem("That answer does not belong to this question.")
    question.accepted_answer = answer
    question.save(update_fields=["accepted_answer"])
    if answer is not None:
        notify(answer.author_id, "accepted", request.user, question=question)
    return Response({"data": {"accepted_answer_id": question.accepted_answer_id}})
