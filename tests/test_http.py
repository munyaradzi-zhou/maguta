import ssl

import httpx
import truststore

from maguta.config import Settings
from maguta.ingest.http import build_client


def _verify_context(client: httpx.Client) -> ssl.SSLContext:
    pool = client._transport._pool  # type: ignore[attr-defined]
    context: ssl.SSLContext = pool._ssl_context
    return context


def test_default_client_verifies_tls_with_certifi() -> None:
    with build_client(Settings()) as client:
        context = _verify_context(client)
        assert not isinstance(context, truststore.SSLContext)
        assert context.verify_mode is ssl.CERT_REQUIRED


def test_system_trust_store_is_opt_in_and_still_verifies() -> None:
    with build_client(Settings(use_system_trust_store=True)) as client:
        context = _verify_context(client)
        assert isinstance(context, truststore.SSLContext)
        assert context.verify_mode is ssl.CERT_REQUIRED


def test_user_agent_header_applied_when_set() -> None:
    with build_client(Settings(http_user_agent="agent/1")) as client:
        assert client.headers["User-Agent"] == "agent/1"
