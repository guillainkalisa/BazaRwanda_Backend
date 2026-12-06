"""Sign up, log in, log out, Google sign-in, and one's own profile."""

import json
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.html import json_script
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from ..models import AuthToken, User
from ..text import plain
from . import presenters
from .common import login_required, scoped
from .errors import NotFound, Problem


def start_session(user):
    return presenters.session(user, AuthToken.issue(user))


# ---- Email and password -----------------------------------------------------


@api_view(["POST"])
@throttle_classes([scoped("signup")])
def signup(request):
    name = plain(request.data.get("name"), 80)
    email = plain(request.data.get("email")).lower()
    password = str(request.data.get("password") or "")

    if len(name) < 2 or not email or not password:
        return Response({"success": False, "error": "Fill in all fields."}, status=400)
    try:
        validate_email(email)
    except DjangoValidationError:
        return Response({"success": False, "error": "Write a valid email address."}, status=400)
    try:
        validate_password(password)
    except DjangoValidationError:
        return Response({"success": False, "error": "Choose a password of at least 8 characters."}, status=400)
    if User.objects.filter(email=email).exists():
        return Response({"success": False, "error": "An account with this email already exists."}, status=409)

    user = User.objects.create_user(email=email, password=password, name=name)
    # The new person is logged in straight away.
    return Response({**start_session(user), "message": "Account created."}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@throttle_classes([scoped("login")])
def login(request):
    email = plain(request.data.get("email")).lower()
    password = str(request.data.get("password") or "")
    user = authenticate(request, username=email, password=password)
    if user is None:
        body = {"success": False, "error": "The email or password is not correct."}
        # An account made with Google has no password: point the person to the Google button.
        existing = User.objects.filter(email=email).first()
        if existing and existing.google_sub and not existing.has_usable_password():
            body.update(error="This account was created with Google.", authMethod="google")
        return Response(body, status=401)
    return Response(start_session(user))


@api_view(["POST"])
def logout(request):
    """Ends this login. Always answers success: the frontend forgets the session anyway."""
    if request.auth is not None:
        request.auth.delete()
    return Response({"success": True})


@api_view(["GET"])
@login_required()
def me(request):
    user = request.user
    return Response(
        {
            "user_id": user.id,
            "user": presenters.session(user, "")["user"],
            # False for an account made with Google that never chose a password.
            "hasPassword": user.has_usable_password(),
        }
    )


# ---- Google -----------------------------------------------------------------
# The frontend opens /api/auth/google in a popup. We send the person to Google,
# Google sends them back to /api/auth/google/callback, and that page hands the
# session to the window that opened the popup, and to no other site.

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
STATE_SALT = "baza.google.state"
STATE_MAX_AGE = 10 * 60


def _popup_answer(message):
    """A tiny page that gives `message` to the frontend window and closes itself."""
    target = settings.FRONTEND_ORIGINS[0] if settings.FRONTEND_ORIGINS else ""
    page = (
        "<!doctype html><meta charset='utf-8'><title>Baza Rwanda</title><p>You can close this window.</p>"
        + json_script({"message": message, "target": target}, "baza-data")
        + "<script>var d=JSON.parse(document.getElementById('baza-data').textContent);"
        "if(window.opener&&d.target){window.opener.postMessage(d.message,d.target)}window.close()</script>"
    )
    response = HttpResponse(page)
    # The popup must keep its link to the window that opened it.
    response["Cross-Origin-Opener-Policy"] = "unsafe-none"
    return response


def _callback_url(request):
    return request.build_absolute_uri(reverse("google-callback"))


def _fetch_json(url, data=None, headers=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    request = urllib.request.Request(url, data=body, headers=headers or {})  # noqa: S310 (fixed https addresses)
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 (fixed https addresses)
        return json.loads(response.read().decode())


def google_start(request):
    if not (settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET):
        return _popup_answer({"error": "Google sign-in is not set up yet. Use your email and password."})
    query = urllib.parse.urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": _callback_url(request),
            "response_type": "code",
            "scope": "openid email profile",
            "state": signing.dumps("google", salt=STATE_SALT),
            "prompt": "select_account",
        }
    )
    return HttpResponseRedirect(f"{GOOGLE_AUTH_URL}?{query}")


def google_callback(request):
    failed = _popup_answer({"error": "Google sign-in did not work. Please try again."})
    try:
        signing.loads(request.GET.get("state", ""), salt=STATE_SALT, max_age=STATE_MAX_AGE)
    except signing.BadSignature:
        return failed
    code = request.GET.get("code")
    if not code:
        return failed
    try:
        tokens = _fetch_json(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": _callback_url(request),
                "grant_type": "authorization_code",
            },
        )
        profile = _fetch_json(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {tokens['access_token']}"})
    except Exception:  # network trouble, a refused code, an unexpected answer
        return failed

    email = str(profile.get("email") or "").lower()
    if not email or not profile.get("email_verified") or not profile.get("sub"):
        return failed

    user = User.objects.filter(Q(google_sub=profile["sub"]) | Q(email=email)).first()
    if user is None:
        user = User.objects.create_user(email=email, name=plain(profile.get("name") or email.split("@")[0], 80))
    if not user.is_active:
        return failed
    changed = []
    if not user.google_sub:
        user.google_sub = profile["sub"]
        changed.append("google_sub")
    if not user.photo and profile.get("picture"):
        user.photo = str(profile["picture"])[:500]
        changed.append("photo")
    if changed:
        user.save(update_fields=changed)
    return _popup_answer(start_session(user))


# ---- Profiles ---------------------------------------------------------------


@api_view(["GET"])
def profile(request, user_id):
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        raise NotFound("User not found.")
    questions = presenters.visible_questions().filter(author=user).order_by("-created_at")
    answers = presenters.visible_answers().filter(author=user).order_by("-created_at")
    return Response(
        {
            "data": {
                "user": presenters.public_user(user),
                "questions": [presenters.question_summary(question) for question in questions],
                "answers": [
                    {
                        "id": answer.id,
                        "question_id": answer.question_id,
                        "question_title": answer.question.title,
                        "question_body": answer.question.body,
                        "body": answer.body,
                        "created_at": presenters.iso(answer.created_at),
                        "score": answer.up - answer.down,
                    }
                    for answer in answers
                ],
            }
        }
    )


@api_view(["PATCH"])
@login_required()
@throttle_classes([scoped("write")])
def update_me(request):
    user = request.user
    changed = []
    if "name" in request.data:
        name = plain(request.data.get("name"), 80)
        if len(name) < 2:
            raise Problem("Write your name.")
        user.name = name
        changed.append("name")
    if "bio" in request.data:
        user.bio = plain(request.data.get("bio"), 200)
        changed.append("bio")
    if "website" in request.data:
        user.website = plain(request.data.get("website"), 120)
        changed.append("website")
    if changed:
        user.save(update_fields=changed)
    return Response({"data": {"user": presenters.public_user(user)}})
