"""Shared HTTP client with timeouts and retry on transient failures."""

from __future__ import annotations

import ssl

import httpx
import truststore
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from maguta.config import Settings

_RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
MAX_ATTEMPTS = 4


def build_client(settings: Settings) -> httpx.Client:
    """An ``httpx.Client`` configured from settings. TLS verification is always on."""
    headers = {"User-Agent": settings.http_user_agent} if settings.http_user_agent else {}
    verify: ssl.SSLContext | bool = True
    if settings.use_system_trust_store:
        verify = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.Client(
        timeout=httpx.Timeout(settings.http_timeout_s),
        follow_redirects=True,
        headers=headers,
        verify=verify,
    )


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in _RETRYABLE_STATUS


@retry(
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(MAX_ATTEMPTS),
    wait=wait_exponential(multiplier=1, min=1, max=20),
    reraise=True,
)
def get(
    client: httpx.Client,
    url: str,
    params: dict[str, str] | None = None,
    auth: httpx.Auth | None = None,
) -> httpx.Response:
    """GET ``url`` and raise for non success status; transient failures are retried.

    ``auth`` applies to this request only, so one shared client never sends one provider's
    credentials to another.
    """
    response = client.get(url, params=params, auth=auth or httpx.USE_CLIENT_DEFAULT)
    response.raise_for_status()
    return response
