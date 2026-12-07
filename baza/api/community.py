"""Notifications, reports and moderation."""

from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from ..auth import IsModerator
from ..models import Answer, Notification, Question, Report
from ..text import plain
from . import presenters
from .answers import ask_again
from .common import as_int, login_required, notify, scoped
from .errors import Forbidden, NotFound, Problem

# ---- Notifications ----------------------------------------------------------


@api_view(["GET"])
@login_required()
def notifications(request):
    ask_again(request.user)
    mine = Notification.objects.filter(user=request.user)
    recent = mine.select_related("actor", "question", "category").order_by("-created_at", "-id")[:50]
    return Response(
        {
            "notifications": [presenters.notification_view(item) for item in recent],
            "unread": mine.filter(read=False).count(),
        }
    )


@api_view(["POST"])
@login_required()
def read_notifications(request):
    mine = Notification.objects.filter(user=request.user, read=False)
    ids = request.data.get("ids")
    if isinstance(ids, list):
        mine = mine.filter(id__in=[i for i in map(as_int, ids) if i])
    mine.update(read=True)
    return Response({"data": {"unread": Notification.objects.filter(user=request.user, read=False).count()}})


def _choices(user):
    return {kind: kind not in user.muted_notifications for kind in Notification.CHOOSABLE}


@api_view(["GET", "PUT"])
@login_required()
def notification_choices(request):
    """Which kinds of notification the person receives. `PUT` changes the kinds it names."""
    user = request.user
    if request.method == "PUT":
        wanted = request.data.get("choices")
        if not isinstance(wanted, dict) or not all(isinstance(value, bool) for value in wanted.values()):
            raise Problem("Send the choices as true or false.")
        unknown = set(wanted) - set(Notification.CHOOSABLE)
        if unknown:
            raise Problem("This kind of notification cannot be switched on or off.")
        choices = {**_choices(user), **wanted}
        user.muted_notifications = [kind for kind in Notification.CHOOSABLE if not choices[kind]]
        user.save(update_fields=["muted_notifications"])
    return Response({"data": {"choices": _choices(user)}})


# ---- Reports ----------------------------------------------------------------


def _target(target_type, target_id):
    model = {"question": Question, "answer": Answer}.get(target_type)
    return model.objects.filter(pk=as_int(target_id)).first() if model else None


@api_view(["POST"])
@login_required("Log in to report this.")
@throttle_classes([scoped("write")])
def create_report(request):
    target_type = request.data.get("target_type")
    target = _target(target_type, request.data.get("target_id"))
    gone = target is None or target.hidden or (target_type == "answer" and target.question.hidden)
    if gone:
        raise NotFound("This is no longer on the site.")
    reason = request.data.get("reason")
    if reason not in Report.Reason.values:
        raise Problem("Choose a reason.")
    if target.author_id == request.user.id:
        raise Forbidden("You cannot report your own post.")

    # Reporting the same post twice changes nothing.
    Report.objects.get_or_create(
        reporter=request.user,
        resolved_action="",
        **{target_type: target},
        defaults={"reason": reason, "details": plain(request.data.get("details"), 500)},
    )
    return Response({"success": True}, status=status.HTTP_201_CREATED)


# ---- Moderation -------------------------------------------------------------


def _cases(wanted):
    """One entry per reported question or answer, with all its reports."""
    cases = {}
    reports = Report.objects.select_related(
        "reporter", "question__author", "answer__author", "answer__question"
    ).order_by("created_at", "id")
    for report in reports:
        target = report.target
        key = (report.target_type, target.id)
        if key not in cases:
            question = target if report.target_type == "question" else target.question
            cases[key] = {
                "target_type": report.target_type,
                "target_id": target.id,
                "question_id": question.id,
                "question_title": question.title,
                "body": target.body,
                "author": target.author.name,
                "author_id": target.author_id,
                "created_at": presenters.iso(target.created_at),
                "hidden": target.hidden,
                "status": "resolved",
                "resolved_action": None,
                "last_reported_at": presenters.iso(report.created_at),
                "reports": [],
            }
        entry = cases[key]
        entry["reports"].append(
            {
                "id": report.id,
                "reason": report.reason,
                "details": report.details,
                "reporter": report.reporter.name,
                "created_at": presenters.iso(report.created_at),
            }
        )
        entry["last_reported_at"] = presenters.iso(report.created_at)
        # A case is open while at least one of its reports has no decision.
        if report.resolved_action:
            entry["resolved_action"] = report.resolved_action
        else:
            entry["status"] = "open"
    found = [entry for entry in cases.values() if entry["status"] == wanted]
    # Most reported first; among equals, the most recently reported first.
    found.sort(key=lambda entry: entry["last_reported_at"], reverse=True)
    found.sort(key=lambda entry: len(entry["reports"]), reverse=True)
    return found


@api_view(["GET"])
@login_required()
@permission_classes([IsModerator])
def moderation_cases(request):
    wanted = "resolved" if request.query_params.get("status") == "resolved" else "open"
    return Response({"cases": _cases(wanted)})


@api_view(["POST"])
@login_required()
@permission_classes([IsModerator])
def resolve_case(request, target_type, target_id):
    target = _target(target_type, target_id)
    if target is None:
        raise NotFound()
    action = request.data.get("action")
    if action not in ("keep", "hide", "restore"):
        raise Problem("Unknown action.")

    was_hidden = target.hidden
    target.hidden = action == "hide"
    target.save(update_fields=["hidden"])
    outcome = "hide" if action == "hide" else "keep"
    Report.objects.filter(**{target_type: target}).update(
        resolved_action=outcome, resolved_by=request.user, resolved_at=timezone.now()
    )

    question = target if target_type == "question" else target.question
    if target.hidden and not was_hidden:
        # The author is told, without the moderator's name.
        notify(target.author_id, "hidden", None, question=question)
        # A hidden answer can no longer be "the answer that solved it".
        if target_type == "answer" and question.accepted_answer_id == target.id:
            question.accepted_answer = None
            question.save(update_fields=["accepted_answer"])

    return Response({"data": {"hidden": target.hidden, "status": "resolved", "resolved_action": outcome}})
