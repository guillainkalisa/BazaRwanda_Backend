"""Every failure is answered as `{"error": "a sentence"}`, which is what the frontend shows."""

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class Problem(APIException):
    """Raise anywhere in a view: `raise Problem("Choose a reason.")`."""

    def __init__(self, message, code=status.HTTP_400_BAD_REQUEST, **extra):
        super().__init__(message)
        self.status_code = code
        self.extra = extra


class NotFound(Problem):
    def __init__(self, message="Not found."):
        super().__init__(message, status.HTTP_404_NOT_FOUND)


class Forbidden(Problem):
    def __init__(self, message):
        super().__init__(message, status.HTTP_403_FORBIDDEN)


def _first_message(detail):
    """The first sentence inside whatever shape DRF used for the error."""
    if isinstance(detail, dict):
        return _first_message(next(iter(detail.values())))
    if isinstance(detail, (list, tuple)):
        return _first_message(detail[0]) if detail else "Something is wrong with the request."
    return str(detail)


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # a bug: Django answers 500 and logs it
    body = {"error": _first_message(exc.detail if isinstance(exc, (APIException, ValidationError)) else response.data)}
    if isinstance(exc, Problem):
        body.update(exc.extra)
    if response.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
        body["error"] = "Too many requests. Wait a moment and try again."
    return Response(body, status=response.status_code)
