"""Log-safe descriptions of HTTP failures.

A `requests` exception message embeds the full request URL, which for Geoapify
carries the API key as a query parameter. Never log the exception object or its
traceback; log this summary instead.
"""
from urllib.parse import urlsplit


def describe_request_error(exc: BaseException) -> str:
    """Exception type, HTTP status and host only - no URL, query string or message."""
    parts = [type(exc).__name__]
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if status is not None:
        parts.append(f"status={status}")
    request = getattr(exc, "request", None) or getattr(response, "request", None)
    url = getattr(request, "url", None)
    if url:
        host = urlsplit(str(url)).hostname
        if host:
            parts.append(f"host={host}")
    return " ".join(parts)
