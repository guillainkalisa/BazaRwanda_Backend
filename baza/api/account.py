"""One's own account: password, email, profile photo, and closing the account."""

import base64
import binascii

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import Http404, HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from ..models import Notification, User, UserPhoto
from ..text import plain
from .common import login_required, scoped
from .errors import Forbidden, Problem

MAX_PHOTO_BYTES = 200 * 1024  # the browser shrinks a photo to about 20 kB before sending it


def _check_password(user, given):
    """Changing something sensitive needs the current password again: a phone left unlocked,
    or a stolen token, must not be enough. An account without a password (Google) is let through."""
    if user.has_usable_password() and not user.check_password(str(given or "")):
        raise Forbidden("The current password is not correct.")


@api_view(["POST"])
@login_required()
@throttle_classes([scoped("login")])
def change_password(request):
    user = request.user
    _check_password(user, request.data.get("current_password"))
    new = str(request.data.get("new_password") or "")
    try:
        validate_password(new, user)
    except DjangoValidationError:
        raise Problem("Choose a password of at least 8 characters.") from None
    user.set_password(new)
    user.save(update_fields=["password"])
    # Every other device is logged out; this one stays.
    user.tokens.exclude(pk=request.auth.pk).delete()
    return Response({"success": True})


@api_view(["POST"])
@login_required()
@throttle_classes([scoped("login")])
def change_email(request):
    user = request.user
    _check_password(user, request.data.get("password"))
    email = plain(request.data.get("email")).lower()
    try:
        validate_email(email)
    except DjangoValidationError:
        raise Problem("Write a valid email address.") from None
    if User.objects.filter(email=email).exclude(pk=user.pk).exists():
        raise Problem("An account with this email already exists.", 409)
    user.email = email
    user.save(update_fields=["email"])
    return Response({"data": {"email": user.email}})


# ---- Profile photo ----------------------------------------------------------


def _image_type(content):
    """Only real JPEG, PNG or WebP files are accepted, judged by their first bytes."""
    if content[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if content[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


@api_view(["PUT", "DELETE"])
@login_required()
@throttle_classes([scoped("write")])
def my_photo(request):
    user = request.user
    if request.method == "DELETE":
        UserPhoto.objects.filter(user=user).delete()
        user.photo = ""
        user.save(update_fields=["photo"])
        return Response({"data": {"photo": ""}})

    # The browser sends the shrunk photo as text: "data:image/jpeg;base64,...."
    image = str(request.data.get("image") or "")
    try:
        content = base64.b64decode(image.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError):
        raise Problem("This is not a photo we can read.") from None
    content_type = _image_type(content)
    if content_type is None:
        raise Problem("Use a JPEG, PNG or WebP photo.")
    if len(content) > MAX_PHOTO_BYTES:
        raise Problem("This photo is too large.")

    now = timezone.now()
    UserPhoto.objects.update_or_create(
        user=user, defaults={"content": content, "content_type": content_type, "updated_at": now}
    )
    # The number changes with every upload, so browsers can keep a photo for a long time.
    user.photo = f"/api/users/{user.id}/photo?v={int(now.timestamp())}"
    user.save(update_fields=["photo"])
    return Response({"data": {"photo": user.photo}})


def photo(request, user_id):
    """The photo itself. A plain page, not counted by the request limits."""
    found = UserPhoto.objects.filter(user_id=user_id, user__is_active=True).first()
    if found is None:
        raise Http404
    response = HttpResponse(bytes(found.content), content_type=found.content_type)
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


# ---- Closing the account ----------------------------------------------------


@api_view(["POST"])
@login_required()
@throttle_classes([scoped("login")])
def delete_account(request):
    """The person disappears; what they wrote stays, without a name. Removing their
    questions would also remove other people's answers, and good answers help everyone."""
    user = request.user
    _check_password(user, request.data.get("password"))
    with transaction.atomic():
        user.tokens.all().delete()
        UserPhoto.objects.filter(user=user).delete()
        Notification.objects.filter(user=user).delete()
        user.followed_categories.clear()
        user.followed_questions.clear()
        user.me_too_questions.clear()
        user.email = f"closed-{user.id}@closed.invalid"  # frees the address for a new account
        user.name = ""
        user.bio = user.website = user.photo = user.google_sub = ""
        user.verification_type = user.verification_label = ""
        user.is_active = user.is_moderator = user.is_staff = user.is_superuser = False
        user.set_unusable_password()
        user.save()
    return Response({"success": True})
