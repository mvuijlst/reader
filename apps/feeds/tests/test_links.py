"""Save to Links: the proxy endpoints, with Links' HTTP mocked."""
import json
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.feeds.models import Feed, Item
from apps.feeds.services import links_client

from .test_views import make_item

LINKS = {"LINKS_URL": "https://links.test", "LINKS_API_TOKEN": "secret-token-123"}

LINK = {
    "id": 42,
    "url": "https://example.com/0",
    "title": "Saved title",
    "description": "Saved description.",
    "created_at": "2026-11-03T10:00:00+00:00",
    "tags": [{"id": 1, "name": "python", "name_en": "python", "name_nl": None}],
    "categories": [],
}

SUGGESTION = {
    "url": "https://example.com/0",
    "title": "Item 0",
    "summary": "A short summary.",
    "tags": [{"name": "python", "id": 12, "existing": True}, {"name": "new-topic", "id": None, "existing": False}],
    "existing_link": None,
    "source": "llm",
}


def answer(status=200, data=None, text=None):
    response = requests.Response()
    response.status_code = status
    response._content = (text if text is not None else json.dumps(data if data is not None else {})).encode()
    response.headers["Content-Type"] = "application/json"
    return response


def links_answers(*answers):
    """Patch requests.request; answers are Responses or exceptions, in order."""
    return mock.patch("apps.feeds.services.links_client.requests.request", side_effect=list(answers))


class LinksTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("me", password="pw-for-tests-only")
        self.client.force_login(self.user)
        self.feed = Feed.objects.create(url="https://a.example/feed", title="Feed A")
        self.item = make_item(
            self.feed, 0,
            content="<p>First <b>paragraph</b> &amp; more.</p><p>Second<br>line.</p><script>x</script>",
        )
        self.suggest_url = reverse("feeds:links-suggest", args=[self.item.pk])
        self.save_url = reverse("feeds:links-save", args=[self.item.pk])
        self.tags_url = reverse("feeds:links-tags")


@override_settings(LINKS_URL="", LINKS_API_TOKEN="")
class NotConfiguredTests(LinksTestCase):
    def test_feature_hidden(self):
        page = self.client.get(reverse("feeds:all")).content.decode()
        self.assertNotIn("links-dialog", page)
        self.assertNotIn('data-action="links"', page)
        self.assertNotIn("Save to Links", page)

    def test_endpoints_404(self):
        with links_answers() as request:
            self.assertEqual(self.client.post(self.suggest_url).status_code, 404)
            self.assertEqual(self.client.post(self.save_url, {"title": "x"}).status_code, 404)
            self.assertEqual(self.client.get(self.tags_url, {"q": "py"}).status_code, 404)
        request.assert_not_called()

    @override_settings(LINKS_URL="https://links.test", LINKS_API_TOKEN="")
    def test_url_without_token_is_not_enough(self):
        self.assertEqual(self.client.post(self.suggest_url).status_code, 404)


@override_settings(**LINKS)
class LinksViewTests(LinksTestCase):
    def test_login_required(self):
        self.client.logout()
        with links_answers() as request:
            for response in (
                self.client.post(self.suggest_url),
                self.client.post(self.save_url, {"title": "x"}),
                self.client.get(self.tags_url, {"q": "py"}),
            ):
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])
        request.assert_not_called()

    def test_csrf_enforced(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.suggest_url).status_code, 403)
        self.assertEqual(client.post(self.save_url).status_code, 403)

    def test_methods(self):
        self.assertEqual(self.client.get(self.suggest_url).status_code, 405)
        self.assertEqual(self.client.get(self.save_url).status_code, 405)
        self.assertEqual(self.client.post(self.tags_url).status_code, 405)

    def test_feature_shown(self):
        page = self.client.get(reverse("feeds:all")).content.decode()
        self.assertIn('id="links-dialog"', page)
        self.assertIn('data-action="links"', page)
        self.assertIn("<kbd>b</kbd>", page)  # in the help overlay
        self.assertNotIn("secret-token-123", page)

    def test_suggest_happy_path(self):
        with links_answers(answer(200, SUGGESTION)) as request:
            response = self.client.post(self.suggest_url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["summary"], "A short summary.")
        self.assertEqual(data["url"], "https://example.com/0")
        self.assertEqual(data["tags"], [{"name": "python", "existing": True}, {"name": "new-topic", "existing": False}])
        self.assertIsNone(data["existing"])
        self.assertEqual(data["source"], "llm")
        self.assertNotIn("secret-token-123", response.content.decode())

        (method, url), kwargs = request.call_args
        self.assertEqual((method, url), ("POST", "https://links.test/api/suggest/"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer secret-token-123")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertTrue(all(kwargs["timeout"]))
        sent = kwargs["json"]
        self.assertEqual(sent["url"], "https://example.com/0")
        self.assertEqual(sent["title"], "Item 0")
        self.assertEqual(sent["text"], "First paragraph & more.\n\nSecond\nline.")

    def test_suggest_finds_link_already_on_links(self):
        with links_answers(answer(200, {**SUGGESTION, "existing_link": LINK})):
            data = self.client.post(self.suggest_url).json()
        self.assertEqual(data["existing"]["id"], 42)
        self.assertEqual(data["title"], "Saved title")
        self.assertEqual(data["summary"], "Saved description.")
        self.assertEqual(data["tags"], [{"name": "python", "existing": True}])
        # The dialog is the link as saved on Links; the model's extra tags stay one click away.
        self.assertEqual(data["source"], "links")
        self.assertEqual(data["suggested_tags"], [{"name": "new-topic", "existing": False}])
        self.item.refresh_from_db()
        self.assertEqual(self.item.links_id, 42)
        # …and the stream marks it as in Links.
        self.assertContains(self.client.get(reverse("feeds:all")), "in-links")

    def test_reopening_shows_the_link_from_links(self):
        Item.objects.filter(pk=self.item.pk).update(links_id=42)
        with links_answers(answer(200, LINK)) as request:
            data = self.client.post(self.suggest_url).json()
        (method, url), _ = request.call_args
        self.assertEqual((method, url), ("GET", "https://links.test/api/links/42/"))
        self.assertEqual(request.call_count, 1)  # no new suggestion needed
        self.assertEqual(data["summary"], "Saved description.")
        self.assertEqual(data["source"], "links")
        self.assertEqual(data["existing"]["id"], 42)

    def test_reopening_after_link_deleted_on_links(self):
        Item.objects.filter(pk=self.item.pk).update(links_id=42)
        with links_answers(answer(404, {"error": "Not found"}), answer(200, SUGGESTION)) as request:
            data = self.client.post(self.suggest_url).json()
        self.assertEqual(request.call_count, 2)
        self.assertIsNone(data["existing"])
        self.item.refresh_from_db()
        self.assertIsNone(self.item.links_id)

    def test_item_without_url(self):
        Item.objects.filter(pk=self.item.pk).update(url="")
        with links_answers() as request:
            self.assertEqual(self.client.post(self.suggest_url).status_code, 400)
        request.assert_not_called()

    def assertLinksError(self, links_response, status, kind):
        with links_answers(links_response):
            response = self.client.post(self.suggest_url)
        self.assertEqual(response.status_code, status)
        data = response.json()
        self.assertEqual(data["kind"], kind)
        self.assertTrue(data["error"])
        self.assertNotIn("secret-token-123", response.content.decode())
        return data["error"]

    def test_error_unreachable(self):
        message = self.assertLinksError(requests.ConnectionError("refused"), 503, "unreachable")
        self.assertIn("Couldn't reach Links", message)

    def test_error_timeout(self):
        message = self.assertLinksError(requests.ReadTimeout("slow"), 503, "unreachable")
        self.assertIn("too long", message)

    def test_error_bad_token(self):
        message = self.assertLinksError(answer(401, {"error": "Invalid token"}), 502, "auth")
        self.assertIn("LINKS_API_TOKEN", message)

    def test_error_rejected(self):
        message = self.assertLinksError(answer(400, {"error": "url is required"}), 422, "rejected")
        self.assertIn("url is required", message)

    def test_error_server(self):
        message = self.assertLinksError(answer(500, text="<h1>Server Error</h1>"), 502, "server")
        self.assertIn("HTTP 500", message)

    def test_error_redirect(self):
        response = answer(301, text="")
        response.headers["Location"] = "https://elsewhere.test/"
        message = self.assertLinksError(response, 502, "server")
        self.assertIn("LINKS_URL", message)

    def test_error_not_json(self):
        self.assertLinksError(answer(200, text="<html>hi</html>"), 502, "server")

    def test_save_creates_and_remembers(self):
        with links_answers(answer(201, {"created": True, "link": LINK})) as request:
            response = self.client.post(self.save_url, {
                "url": "https://example.com/0",
                "title": " Saved title ",
                "description": "Saved description.",
                "tags": ["python", "new-topic", "Python", "  ", "spaced   out"],
            })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["created"])
        self.assertEqual(data["links_id"], 42)
        (method, url), kwargs = request.call_args
        self.assertEqual((method, url), ("POST", "https://links.test/api/links/"))
        self.assertEqual(kwargs["json"], {
            "url": "https://example.com/0",
            "title": "Saved title",
            "description": "Saved description.",
            "tags": ["python", "new-topic", "spaced out"],
            "replace_tags": True,
        })
        self.assertEqual(request.call_args.kwargs["timeout"], (links_client.CONNECT_TIMEOUT, 60))
        self.item.refresh_from_db()
        self.assertEqual(self.item.links_id, 42)
        self.assertIsNotNone(self.item.links_saved_at)

    def test_save_replaces_tags_so_removing_one_sticks(self):
        # The dialog shows every tag the link has; Links merges unless told to replace.
        with links_answers(answer(200, {"created": False, "link": LINK})) as request:
            self.client.post(self.save_url, {"title": "t"})  # all tags removed
        sent = request.call_args.kwargs["json"]
        self.assertEqual(sent["tags"], [])
        self.assertIs(sent["replace_tags"], True)

    def test_save_timeout_says_it_may_have_been_saved(self):
        with links_answers(requests.ReadTimeout("slow")):
            response = self.client.post(self.save_url, {"title": "t"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("may still have been saved", response.json()["error"])
        self.assertIn("open it again", response.json()["error"])
        self.item.refresh_from_db()
        self.assertIsNone(self.item.links_id)

    def test_save_connect_timeout_is_just_unreachable(self):
        with links_answers(requests.ConnectTimeout("no route")):
            response = self.client.post(self.save_url, {"title": "t"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("may still have been saved", response.json()["error"])

    def test_after_a_save_timeout_reopening_finds_the_link_and_saving_records_it(self):
        with links_answers(requests.ReadTimeout("slow")):
            self.client.post(self.save_url, {"title": "t"})
        # It did get saved on Links. Reopening: no links_id, so suggest runs and reveals it.
        with links_answers(answer(200, {**SUGGESTION, "existing_link": LINK})):
            data = self.client.post(self.suggest_url).json()
        self.assertEqual(data["existing"]["id"], 42)
        self.assertEqual(data["source"], "links")
        self.item.refresh_from_db()
        self.assertEqual(self.item.links_id, 42)
        self.assertIsNone(self.item.links_saved_at)
        # Saving from that dialog records both.
        with links_answers(answer(200, {"created": False, "link": LINK})):
            self.client.post(self.save_url, {"title": "t", "tags": ["python"]})
        self.item.refresh_from_db()
        self.assertEqual(self.item.links_id, 42)
        self.assertIsNotNone(self.item.links_saved_at)

    def test_suggest_timeout_stays_within_45_seconds(self):
        with links_answers(answer(200, SUGGESTION)) as request:
            self.client.post(self.suggest_url)
        self.assertLessEqual(request.call_args.kwargs["timeout"][1], 45)

    def test_save_updates_existing(self):
        with links_answers(answer(200, {"created": False, "link": LINK, **LINK})):
            data = self.client.post(self.save_url, {"title": "t", "tags": ["python"]}).json()
        self.assertFalse(data["created"])
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.links_saved_at)

    def test_save_falls_back_to_item_url(self):
        with links_answers(answer(201, {"created": True, "link": LINK})) as request:
            self.client.post(self.save_url, {"title": "t"})
        self.assertEqual(request.call_args.kwargs["json"]["url"], "https://example.com/0")

    def test_save_refuses_other_schemes(self):
        with links_answers() as request:
            response = self.client.post(self.save_url, {"url": "javascript:alert(1)"})
        self.assertEqual(response.status_code, 400)
        request.assert_not_called()

    def test_save_error_leaves_item_alone(self):
        with links_answers(answer(401, {"error": "nope"})):
            response = self.client.post(self.save_url, {"title": "t"})
        self.assertEqual(response.status_code, 502)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.links_saved_at)
        self.assertIsNone(self.item.links_id)

    def test_tag_autocomplete(self):
        tags = {"tags": [{"id": 1, "name": "python", "count": 12}, {"id": 2, "name": "pytest", "count": 3}], "total_count": 2}
        with links_answers(answer(200, tags)) as request:
            response = self.client.get(self.tags_url, {"q": "py"})
        self.assertEqual(response.json(), {"tags": [{"name": "python", "count": 12}, {"name": "pytest", "count": 3}]})
        (method, url), kwargs = request.call_args
        self.assertEqual((method, url), ("GET", "https://links.test/api/tags/"))
        self.assertEqual(kwargs["params"]["q"], "py")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer secret-token-123")

    def test_tag_autocomplete_asks_for_compact_and_reads_it(self):
        compact = {"tags": [{"id": 1, "name": "python", "count": 12}]}
        with links_answers(answer(200, compact)) as request:
            response = self.client.get(self.tags_url, {"q": "py"})
        self.assertEqual(response.json(), {"tags": [{"name": "python", "count": 12}]})
        self.assertEqual(request.call_args.kwargs["params"], {"q": "py", "page_size": 10, "compact": 1})

    def test_tag_autocomplete_reads_other_shapes(self):
        shapes = (
            [{"id": 1, "name": "python", "count": 12}],        # a bare list
            {"results": [{"id": 1, "name": "python", "count": 12}]},
            {"tags": [{"id": 1, "name": "python", "count": 12, "category_counts": {"x": 1}}]},  # older Links
        )
        for shape in shapes:
            with self.subTest(shape=shape), links_answers(answer(200, shape)):
                self.assertEqual(self.client.get(self.tags_url, {"q": "py"}).json(), {"tags": [{"name": "python", "count": 12}]})

    def test_tag_autocomplete_tolerates_junk(self):
        junk = {"tags": ["plain", {"name": ""}, {"id": 3}, 7, {"name": "ok", "count": "many"}]}
        with links_answers(answer(200, junk)):
            tags = self.client.get(self.tags_url, {"q": "p"}).json()["tags"]
        self.assertEqual(tags, [{"name": "plain", "count": 0}, {"name": "ok", "count": 0}])
        with links_answers(answer(200, {"tags": None})):
            self.assertEqual(self.client.get(self.tags_url, {"q": "p"}).json(), {"tags": []})

    def test_tag_autocomplete_empty_query(self):
        with links_answers() as request:
            self.assertEqual(self.client.get(self.tags_url, {"q": " "}).json(), {"tags": []})
        request.assert_not_called()

    def test_tag_autocomplete_error(self):
        with links_answers(requests.ConnectionError()):
            response = self.client.get(self.tags_url, {"q": "py"})
        self.assertEqual(response.status_code, 503)


class DatabasePathTests(SimpleTestCase):
    def test_default_and_override(self):
        import importlib
        import os
        from reader import settings as s

        with mock.patch.dict(os.environ, {"READER_DB_PATH": "/data/r.sqlite3"}):
            self.assertEqual(str(importlib.reload(s).DATABASES["default"]["NAME"]), "/data/r.sqlite3")
        with mock.patch.dict(os.environ, {"READER_DB_PATH": ""}):
            self.assertEqual(importlib.reload(s).DATABASES["default"]["NAME"], s.BASE_DIR / "db.sqlite3")


class PlainTextTests(SimpleTestCase):
    def test_paragraphs_and_entities(self):
        text = links_client.plain_text("<h2>Head</h2><p>A&nbsp;b &lt;c&gt;</p><ul><li>one</li><li>two</li></ul>")
        self.assertEqual(text, "Head\n\nA b <c>\n\none\n\ntwo")

    def test_truncated_at_a_word(self):
        text = links_client.plain_text("<p>" + "word " * 10_000 + "</p>", limit=1000)
        self.assertLessEqual(len(text), 1001)
        self.assertTrue(text.endswith("word…"))

    def test_empty(self):
        self.assertEqual(links_client.plain_text(""), "")
