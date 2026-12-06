"""Cleaning what people write before it is stored."""

import html

import nh3

# What the answer editor and the guide form can produce. Everything else is removed.
ALLOWED_TAGS = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "blockquote",
    "pre",
    "code",
    "a",
}
ALLOWED_ATTRIBUTES = {"a": {"href"}}


def clean_html(value):
    """Answer HTML with scripts, event handlers, styles and unknown tags removed."""
    return nh3.clean(
        str(value or ""),
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    ).strip()


def has_text(cleaned_html):
    """False for HTML that shows nothing, such as `<p></p>`."""
    return bool(nh3.clean(cleaned_html, tags=set()).replace("\xa0", " ").strip())


def plain(value, limit=None):
    """Plain text: trimmed, without control characters, cut to `limit`."""
    text = "".join(ch for ch in str(value or "") if ch in "\n\t" or ord(ch) >= 32).strip()
    return text[:limit] if limit else text


def escaped(value, limit=None):
    """Plain text made safe to place inside HTML (used for replies)."""
    return html.escape(plain(value, limit), quote=False)
