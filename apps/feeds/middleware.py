"""Response headers set on every page: the Content-Security-Policy, and Vary
for the htmx headers.

Content-Security-Policy
-----------------------

Feed content is sanitized server-side, but it is still third-party HTML in our
origin, so the CSP is a second wall: no inline scripts, no framing, scripts
only from ourselves (htmx is served from static/js, not a CDN, so no other
host can supply a script). Images and media may come from anywhere because
that's what feeds link to.

Vary: HX-Request, HX-Target
---------------------------
The stream URLs answer an htmx request with just the main pane and any other
request with the whole page. Without Vary, the browser keeps whichever came
last under the URL, and when the app starts again or goes back in history it
may show the cached main pane as if it were the page: no <head>, so no CSS.
"""

from django.utils.cache import patch_vary_headers

POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src * data: blob:",
        "media-src *",
        "connect-src 'self'",
        "frame-src 'none'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/admin/"):
            response.headers.setdefault("Content-Security-Policy", POLICY)
        return response


class VaryOnHtmxMiddleware:
    """Keep htmx fragments and full pages apart in the browser's cache."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        patch_vary_headers(response, ("HX-Request", "HX-Target"))
        return response
