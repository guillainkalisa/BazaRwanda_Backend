"""Finds questions that look like the one being typed, across the whole site, so people
find an existing answer instead of asking the same thing again.

The scoring is the one the frontend uses on its own (src/utils/similar.js): the share of the
typed words found in a question, a word in the title counting double a word in the details."""

import re
import unicodedata
from functools import reduce
from operator import or_

from django.db.models import Q

from .api import presenters

# Small words that say nothing about the subject (English, French, Kinyarwanda).
STOP_WORDS = frozenset(
    (
        "a an the and or of to in on at for from with by is are was were be do does did can could should would will "
        "how what where when which who why i my me we our you your it its this that there if not no yes get need want "
        "have has "
        "le la les un une des de du et ou en au aux pour avec est sont je mon ma nous vous comment que qui quoi "
        "ni mu ku na cyangwa iki he ryari nde gute ese kuri ya yo wa za cya bya"
    ).split()
)
MAX_WORDS = 12
CANDIDATES = 300  # the most questions scored for one search
THRESHOLD = 0.4
LIMIT = 5


def keywords(text):
    """The words that carry the subject: lower case, without accents, each once."""
    bare = unicodedata.normalize("NFD", str(text or "").lower())
    bare = "".join(ch for ch in bare if not unicodedata.combining(ch))
    words = []
    for word in re.split(r"[^a-z0-9]+", bare):
        if len(word) > 1 and word not in STOP_WORDS and word not in words:
            words.append(word)
    return words


def find(title, exclude=None, limit=LIMIT):
    wanted = keywords(title)[:MAX_WORDS]
    if len(wanted) < 2:
        return []

    mentions_one = reduce(or_, (Q(title__icontains=word) | Q(body__icontains=word) for word in wanted))
    # A question linked to an earlier one is left out: the earlier one holds the answers.
    candidates = presenters.visible_questions().filter(mentions_one, duplicate_of__isnull=True).order_by("-created_at")
    if exclude:
        candidates = candidates.exclude(pk=exclude)

    scored = []
    for question in candidates[:CANDIDATES]:
        in_title, in_body = set(keywords(question.title)), set(keywords(question.body))
        points = sum(2 if word in in_title else 1 if word in in_body else 0 for word in wanted)
        score = points / (len(wanted) * 2)
        if score >= THRESHOLD:
            scored.append((score, question.answer_count, question.id, question))
    scored.sort(key=lambda entry: entry[:3], reverse=True)
    return [entry[3] for entry in scored[:limit]]
