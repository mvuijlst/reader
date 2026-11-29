from .services import links_client


def links(request):
    """`links_enabled` for the templates: Save to Links shows only when it's set up."""
    return {"links_enabled": links_client.is_configured()}
