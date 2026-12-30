"""Pages made for link previews and search engines.

WhatsApp and Google read a page before any JavaScript runs, so the address of a question
must already carry its title and its answers in the HTML. The view here takes the frontend's
own `index.html`, puts the question's title, preview tags and text into it, and sends that.
A person gets the same page: the app starts on top of it as usual.

The site's host sends `/questions/<id>…`, `/sitemap.xml` and `/robots.txt` here
(docs/deployment.md)."""

import html
import json
import logging
import re
import time
import urllib.request

import nh3
from django.conf import settings
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET

from .api import presenters
from .api.presenters import iso

log = logging.getLogger(__name__)

SHELL_SECONDS = 300  # how long one copy of the frontend's index.html is reused
PAGE_SECONDS = 300  # how long a preview or a search engine may reuse a page
DESCRIPTION_LENGTH = 200
MAX_ANSWERS = 30
SITEMAP_LIMIT = 50000  # the most addresses one sitemap file may hold

# Used when the frontend cannot be reached: the text is still readable, without the app.
PLAIN_SHELL = (
    '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="UTF-8" />\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
    '<title>Baza Rwanda</title>\n</head>\n<body>\n<div id="app"></div>\n</body>\n</html>\n'
)

_shell = {"text": None, "at": 0.0}


def site_url():
    return settings.SITE_URL.rstrip("/")


def question_url(question):
    slug = question.slug
    return f"{site_url()}/questions/{question.id}" + (f"/{slug}" if slug else "")


# ---- The frontend's index.html ------------------------------------------------


def fetch_shell():
    """The frontend's `index.html`, straight from the site."""
    address = f"{site_url()}/index.html"
    with urllib.request.urlopen(address, timeout=5) as response:  # noqa: S310 (our own setting)
        return response.read().decode("utf-8")


def shell():
    """The frontend's `index.html`, fetched at most every few minutes. When the site does
    not answer, the last good copy is used, and a bare page if there never was one."""
    now = time.monotonic()
    if _shell["text"] is None or now - _shell["at"] > SHELL_SECONDS:
        try:
            text = fetch_shell()
            if 'id="app"' not in text:
                raise ValueError("no #app element in the frontend's index.html")
            _shell["text"] = text
        except Exception as problem:  # noqa: BLE001 (any failure means: keep what we have)
            log.warning("Could not fetch the frontend's index.html: %s", problem)
        _shell["at"] = now  # also after a failure: do not ask again on every request
    return _shell["text"] or PLAIN_SHELL


def forget_shell():
    _shell.update(text=None, at=0.0)


# What the page of one question replaces in the head of index.html.
_REPLACED_TAGS = re.compile(
    r"<title>.*?</title>\s*"
    r'|<meta\s+name="(?:description|twitter:title|twitter:description)"[^>]*>\s*'
    r'|<meta\s+property="og:(?:title|description|url|type)"[^>]*>\s*'
    r'|<link\s+rel="canonical"[^>]*>\s*',
    re.DOTALL,
)
_PAGE_LANGUAGE = re.compile(r'(<html\b[^>]*?\blang=")[^"]*(")')
_APP_ELEMENT = re.compile(r'(<div id="app"[^>]*>)\s*(</div>)')


def fill_shell(page, head, body, language=""):
    """`page` with its general title and preview tags replaced by `head`, and `body`
    placed where the app starts (the app replaces it when it has loaded). `language` is
    announced as the language of the page when it is known."""
    page = _REPLACED_TAGS.sub("", page)
    page = page.replace("</head>", f"{head}</head>", 1)
    if language:
        page = _PAGE_LANGUAGE.sub(lambda match: f"{match.group(1)}{language}{match.group(2)}", page, count=1)
    return _APP_ELEMENT.sub(lambda match: f"{match.group(1)}{body}{match.group(2)}", page, count=1)


# ---- Text -----------------------------------------------------------------------

_BLOCK_END = re.compile(r"</(?:p|li|h[1-6]|blockquote|pre|ul|ol)>|<br\s*/?>", re.IGNORECASE)


def text_of(cleaned_html):
    """The words of an answer, without its HTML."""
    spaced = _BLOCK_END.sub(" ", cleaned_html or "")
    return " ".join(html.unescape(nh3.clean(spaced, tags=set())).split())


def shortened(text, limit=DESCRIPTION_LENGTH):
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"


def best_answer(question, answers):
    """The answer a preview shows: the one marked as the solution, else the most useful."""
    for answer in answers:
        if answer.id == question.accepted_answer_id:
            return answer
    return max(answers, key=lambda answer: (answer.up - answer.down, -answer.id), default=None)


def json_for_script(data):
    """JSON that is safe inside a <script> element."""
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


# ---- Structured data: what Google reads to show the answer in its results ---------


def _person(user):
    data = {"@type": "Person", "name": user.name or "Anonymous"}
    if presenters.public_id(user):
        data["url"] = f"{site_url()}/users/{user.id}"
    return data


def _answer_data(answer, address):
    return {
        "@type": "Answer",
        "text": text_of(answer.body),
        "url": f"{address}#answer-{answer.id}",
        "datePublished": iso(answer.created_at),
        "upvoteCount": answer.up,
        "author": _person(answer.author),
    }


def structured_data(question, answers, address):
    best = best_answer(question, answers)
    entity = {
        "@type": "Question",
        "name": question.title,
        "text": question.body or question.title,
        "answerCount": len(answers),
        "upvoteCount": question.up,
        "datePublished": iso(question.created_at),
        "author": _person(question.author),
    }
    if question.language:
        entity["inLanguage"] = question.language
    if best is not None:
        accepted = best.id == question.accepted_answer_id
        others = [answer for answer in answers if answer.id != best.id] if accepted else answers
        if accepted:
            entity["acceptedAnswer"] = _answer_data(best, address)
        if others:
            entity["suggestedAnswer"] = [_answer_data(answer, address) for answer in others]
    return {"@context": "https://schema.org", "@type": "QAPage", "mainEntity": entity}


# ---- The views ----------------------------------------------------------------------


def _page(text, status=200):
    response = HttpResponse(text, status=status, content_type="text/html; charset=utf-8")
    if status == 200:
        response["Cache-Control"] = f"public, max-age={PAGE_SECONDS}"
    return response


@require_GET
def question_page(request, question_id, slug=""):
    question = presenters.visible_questions().filter(pk=question_id).first()
    if question is None:
        # The app shows its own "not found" page; the status tells search engines.
        return _page(shell(), status=404)

    answers = list(presenters.visible_answers().filter(question=question).order_by("created_at", "id")[:MAX_ANSWERS])
    best = best_answer(question, answers)
    # A question linked to an earlier one tells search engines that the earlier one counts.
    original = question.duplicate_of if question.duplicate_of_id and not question.duplicate_of.hidden else None
    address = question_url(original or question)
    description = shortened(text_of(best.body) if best else question.body) or question.title
    context = {
        "question": question,
        # In the language of the question, like the rest of the text on the page.
        "topic": question.category.names[question.language or "en"],
        "answers": answers,
        "best": best,
        "original": original,
        "address": address,
        "description": description,
        "site_url": site_url(),
        "structured_data": json_for_script(structured_data(question, answers, address)),
    }
    head = render_to_string("baza/question_head.html", context)
    body = render_to_string("baza/question_body.html", context)
    return _page(fill_shell(shell(), head, body, question.language))


@require_GET
def app_page(request):
    """The app without anything added, for addresses that are not one question."""
    return _page(shell())


@require_GET
def sitemap(request):
    questions = presenters.visible_questions().filter(duplicate_of__isnull=True).order_by("-created_at")[:SITEMAP_LIMIT]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    lines.append(f"<url><loc>{site_url()}/</loc></url>")
    lines.append(f"<url><loc>{site_url()}/guidelines</loc></url>")
    for question in questions:
        changed = (question.edited_at or question.created_at).date().isoformat()
        lines.append(f"<url><loc>{html.escape(question_url(question))}</loc><lastmod>{changed}</lastmod></url>")
    lines.append("</urlset>")
    response = HttpResponse("\n".join(lines) + "\n", content_type="application/xml; charset=utf-8")
    response["Cache-Control"] = "public, max-age=3600"
    return response


@require_GET
def robots(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /api/",
        "Disallow: /admin/",
        "Disallow: /auth/",
        "Disallow: /settings",
        "Disallow: /notifications",
        "Disallow: /moderation",
        "",
        f"Sitemap: {site_url()}/sitemap.xml",
    ]
    response = HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=3600"
    return response
