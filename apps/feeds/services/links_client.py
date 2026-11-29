"""Talk to Links, the owner's bookmark site, for "Save to Links".

Server-to-server only: the browser talks to Reader, Reader talks to Links with
the API token from settings (LINKS_URL, LINKS_API_TOKEN). The token goes in the
Authorization header and nowhere else: not in URLs, error messages or logs.

Every failure is a LinksError with a message fit to show the user and a `kind`
the views turn into a status code: "unreachable", "auth", "rejected" (Links
said 4xx about what we sent) or "server" (5xx, or an answer that isn't JSON).
"""
import logging
import re

import requests
from django.conf import settings

from .sanitize import clean_text

log = logging.getLogger(__name__)

CONNECT_TIMEOUT = 5
READ_TIMEOUT = 15
SUGGEST_READ_TIMEOUT = 45  # Links may ask a language model for the summary
SAVE_READ_TIMEOUT = 60  # a new link can be slow to save on Links
TEXT_LIMIT = 20_000  # characters of article text sent along with a suggest request


class LinksError(Exception):
    def __init__(self, message, kind="server", status=None, timed_out=False):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status = status
        # Links got the request but didn't answer in time: what we asked for may
        # still have happened there.
        self.timed_out = timed_out


def is_configured():
    return bool(settings.LINKS_URL and settings.LINKS_API_TOKEN)


def _error_message(response):
    try:
        data = response.json()
    except ValueError:
        return ""
    if isinstance(data, dict):
        for key in ("error", "detail", "message"):
            if isinstance(data.get(key), str):
                return data[key][:300]
    return ""


def _request(method, path, *, json=None, params=None, read_timeout=READ_TIMEOUT, allow_list=False):
    if not is_configured():
        raise LinksError("Links isn't configured.", kind="unreachable")
    url = settings.LINKS_URL + path
    try:
        response = requests.request(
            method,
            url,
            json=json,
            params=params,
            headers={
                "Authorization": f"Bearer {settings.LINKS_API_TOKEN}",
                "Accept": "application/json",
                "User-Agent": "Reader (Save to Links)",
            },
            timeout=(CONNECT_TIMEOUT, read_timeout),
            # A redirect would mean LINKS_URL is wrong (http vs https, a missing
            # path); following it could also carry the token somewhere else.
            allow_redirects=False,
        )
    except requests.ConnectTimeout:
        raise LinksError("Links took too long to answer. Try again in a moment.", kind="unreachable")
    except requests.ReadTimeout:
        raise LinksError("Links took too long to answer. Try again in a moment.", kind="unreachable", timed_out=True)
    except requests.RequestException as e:
        log.warning("Links %s %s failed: %s", method, path, type(e).__name__)
        raise LinksError("Couldn't reach Links. Is it up, and is LINKS_URL right?", kind="unreachable")

    status = response.status_code
    if status in (401, 403):
        raise LinksError(
            "Links didn't accept Reader's API token. Make a new one on Links and put it in LINKS_API_TOKEN.",
            kind="auth", status=status,
        )
    if 300 <= status < 400:
        raise LinksError(
            f"Links answered with a redirect (HTTP {status}). Check LINKS_URL, including https://.",
            kind="server", status=status,
        )
    if 400 <= status < 500:
        detail = _error_message(response)
        raise LinksError(
            f"Links refused that: {detail}" if detail else f"Links refused that (HTTP {status}).",
            kind="rejected", status=status,
        )
    if status >= 500:
        raise LinksError(f"Links had a problem (HTTP {status}). Try again later.", kind="server", status=status)
    try:
        data = response.json()
    except ValueError:
        raise LinksError("Links sent an answer Reader doesn't understand.", kind="server", status=status)
    if not isinstance(data, dict) and not (allow_list and isinstance(data, list)):
        raise LinksError("Links sent an answer Reader doesn't understand.", kind="server", status=status)
    return status, data


# --- article text --------------------------------------------------------------

_NOT_TEXT = re.compile(r"<(script|style)\b.*?</\1\s*>", re.I | re.S)  # stored HTML is sanitized; just in case
_BLOCK_END = re.compile(r"</(?:p|div|li|h[1-6]|blockquote|tr|pre|figure|figcaption|section|article|ul|ol|table)>", re.I)
_LINE_BREAK = re.compile(r"<(?:br|hr)\b[^>]*>", re.I)
_SPACES = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")


def plain_text(fragment, limit=TEXT_LIMIT):
    """The article as plain text with paragraphs kept, cut at a word near `limit`."""
    if not fragment:
        return ""
    marked = _LINE_BREAK.sub("\n", _BLOCK_END.sub("\n\n", _NOT_TEXT.sub("", fragment)))
    lines = [clean_text(line) for line in marked.split("\n")]
    text = _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
    text = _SPACES.sub(" ", text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit * 0.9 else cut).rstrip() + "…"


# --- the calls -------------------------------------------------------------------


def _tag_names(tags):
    names = []
    for tag in tags or []:
        name = tag.get("name") if isinstance(tag, dict) else tag
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    return names


def _link(data):
    """The parts of a serialized Links link that Reader uses."""
    if not isinstance(data, dict) or data.get("id") is None:
        return None
    return {
        "id": data["id"],
        "url": data.get("url") or "",
        "title": data.get("title") or "",
        "description": data.get("description") or "",
        "tags": _tag_names(data.get("tags")),
        "created_at": data.get("created_at") or "",
    }


def suggest(url, title="", text=""):
    """POST /api/suggest/: Links' summary and tags for an article, and the link if
    it's already saved there."""
    payload = {"url": url}
    if title:
        payload["title"] = title
    if text:
        payload["text"] = text
    _, data = _request("POST", "/api/suggest/", json=payload, read_timeout=SUGGEST_READ_TIMEOUT)
    tags = []
    for tag in data.get("tags") or []:
        if isinstance(tag, dict) and isinstance(tag.get("name"), str) and tag["name"].strip():
            tags.append({"name": tag["name"].strip(), "existing": bool(tag.get("existing"))})
    return {
        "url": data.get("url") or url,
        "title": data.get("title") or title,
        "summary": data.get("summary") or "",
        "tags": tags,
        "existing_link": _link(data.get("existing_link")),
        "source": data.get("source") or "",
    }


def get_link(link_id):
    """GET /api/links/<id>/, or None when Links no longer has it."""
    try:
        _, data = _request("GET", f"/api/links/{int(link_id)}/")
    except LinksError as e:
        if e.status == 404:
            return None
        raise
    return _link(data)


def save_link(url, title, description, tags):
    """POST /api/links/ (upsert by URL). Returns (created, link)."""
    # Reader's dialog always shows the link's whole tag list (an existing link's tags
    # come prefilled), so what's in it replaces what Links has: removing a tag in the
    # dialog has to remove it there. Links merges tags unless told to replace.
    try:
        status, data = _request(
            "POST", "/api/links/",
            json={"url": url, "title": title, "description": description, "tags": list(tags), "replace_tags": True},
            read_timeout=SAVE_READ_TIMEOUT,
        )
    except LinksError as e:
        if e.timed_out:
            raise LinksError(
                "Links didn't answer in time, so it may still have been saved. "
                "Close this and open it again to check.",
                kind="unreachable", timed_out=True,
            )
        raise
    link = _link(data.get("link")) or _link(data)
    if not link:
        raise LinksError("Links saved it but didn't say under which id.", kind="server", status=status)
    created = data.get("created")
    return (status == 201 if created is None else bool(created)), link


def search_tags(query, limit=10):
    """GET /api/tags/?q=: tag names for autocomplete, most used first.

    Asks for the compact shape; reads that and the older one (an object with a
    "tags" list of full tag objects) alike, as older Links deploys ignore compact.
    """
    _, data = _request(
        "GET", "/api/tags/",
        params={"q": query, "page_size": limit, "compact": 1}, allow_list=True,
    )
    if isinstance(data, dict):
        data = data.get("tags") if isinstance(data.get("tags"), list) else data.get("results")
    tags = []
    for tag in data if isinstance(data, list) else []:
        name = tag.get("name") if isinstance(tag, dict) else tag
        if not isinstance(name, str) or not name.strip():
            continue
        count = tag.get("count") if isinstance(tag, dict) else 0
        tags.append({"name": name.strip(), "count": count if isinstance(count, int) and not isinstance(count, bool) else 0})
    return tags[:limit]
