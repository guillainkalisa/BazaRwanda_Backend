"""Logging in with a token: `Authorization: Bearer <token>`."""

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission

from .models import AuthToken


class TokenAuthentication(BaseAuthentication):
    keyword = "bearer"

    def authenticate(self, request):
        parts = get_authorization_header(request).decode("latin-1").split()
        if len(parts) != 2 or parts[0].lower() != self.keyword:
            return None  # a visitor
        token = (
            AuthToken.objects.select_related("user")
            .filter(key_hash=AuthToken.fingerprint(parts[1]), expires_at__gt=timezone.now())
            .first()
        )
        # A token that is unknown or too old means the session has ended. The frontend
        # logs the person out when it gets this answer.
        if token is None or not token.user.is_active:
            raise AuthenticationFailed("Your session has ended. Please log in again.")
        return token.user, token

    def authenticate_header(self, request):
        return "Bearer"  # makes "not logged in" a 401 instead of a 403


class IsModerator(BasePermission):
    message = "Only moderators can do this."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_moderator)
