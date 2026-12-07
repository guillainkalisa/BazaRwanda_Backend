"""Small things every group of endpoints uses."""

from functools import wraps

from rest_framework.exceptions import NotAuthenticated, Throttled
from rest_framework.throttling import SimpleRateThrottle

from ..models import Notification, User


def login_required(message="Log in first."):
    """Answers 401 with `message` to a visitor."""

    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                raise NotAuthenticated(message)
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


def scoped(name):
    """`@throttle_classes([scoped("login")])` limits one endpoint by the rate named in settings,
    counted per signed-in person, or per address for visitors."""

    class Throttle(SimpleRateThrottle):
        scope = name

        def get_cache_key(self, request, view):
            ident = request.user.pk if request.user.is_authenticated else self.get_ident(request)
            return self.cache_format % {"scope": self.scope, "ident": ident}

    return Throttle


def check_rate(request, name):
    """For a view that serves several methods and limits only one of them."""
    throttle = scoped(name)()
    if not throttle.allow_request(request, None):
        raise Throttled(throttle.wait())


def notify(user_id, kind, actor=None, question=None, category=None):
    """Adds a line under someone's bell. Nobody is told about their own action, or about
    a kind of event they switched off."""
    if not user_id or (actor is not None and user_id == actor.id):
        return
    if User.objects.filter(pk=user_id, muted_notifications__contains=[kind]).exists():
        return
    Notification.objects.create(user_id=user_id, type=kind, actor=actor, question=question, category=category)


def as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
