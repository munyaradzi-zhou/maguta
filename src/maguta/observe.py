"""Tracing with Langfuse: one trace per question, a generation per model call, a span per tool.

Tracing is on when the Langfuse keys are set (``LANGFUSE_PUBLIC_KEY``, ``LANGFUSE_SECRET_KEY``
and ``LANGFUSE_HOST`` or ``LANGFUSE_BASE_URL``, or the same names with the ``MAGUTA_``
prefix) and off otherwise; with
tracing off every call here does nothing, so the agent runs the same either way. Spans nest
through the OpenTelemetry context, so a model call made inside a question's span lands in
that question's trace without passing anything around.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from typing import Any

import truststore
from langfuse import Langfuse

from maguta.config import Settings

log = logging.getLogger(__name__)


class _State:
    client: Langfuse | None = None


_state = _State()


class Observation:
    """One open span or generation; ``update`` is a no op when tracing is off."""

    def __init__(self, span: Any = None) -> None:
        self._span = span

    def update(self, **fields: Any) -> None:
        if self._span is not None:
            self._span.update(**{k: v for k, v in fields.items() if v is not None})


def configure(settings: Settings, environment: str = "local") -> bool:
    """Start the Langfuse client when its keys are set; returns whether tracing is on."""
    public, secret = settings.langfuse_public_key, settings.langfuse_secret_key
    if not (public and secret and settings.langfuse_host):
        _state.client = None
        log.info("tracing off: Langfuse keys not set")
        return False
    if settings.use_system_trust_store:
        # Langfuse's API client and span exporter verify TLS with certifi; behind an HTTPS
        # inspecting proxy only the operating system store trusts the proxy's root.
        truststore.inject_into_ssl()
    _state.client = Langfuse(
        public_key=public,
        secret_key=secret.get_secret_value(),
        base_url=settings.langfuse_host,
        environment=environment,
        release=version("maguta"),
    )
    return True


def enabled() -> bool:
    return _state.client is not None


@contextmanager
def span(name: str, *, as_type: str = "span", **fields: Any) -> Iterator[Observation]:
    """Open a span (or ``as_type="generation"``, ``"tool"``, ``"agent"``) for the block."""
    if _state.client is None:
        yield Observation()
        return
    kwargs = {k: v for k, v in fields.items() if v is not None}
    with _state.client.start_as_current_observation(name=name, as_type=as_type, **kwargs) as obs:  # type: ignore[call-overload]
        yield Observation(obs)


def score(name: str, value: float | str, comment: str | None = None) -> None:
    """Score the current trace (e.g. whether the answer was verified)."""
    if _state.client is not None:
        if isinstance(value, str):
            _state.client.score_current_trace(
                name=name, value=value, comment=comment, data_type="CATEGORICAL"
            )
        else:
            _state.client.score_current_trace(name=name, value=value, comment=comment)


def trace_id() -> str | None:
    return _state.client.get_current_trace_id() if _state.client is not None else None


def trace_url(trace: str | None) -> str | None:
    if _state.client is None or trace is None:
        return None
    return _state.client.get_trace_url(trace_id=trace)


def flush() -> None:
    if _state.client is not None:
        _state.client.flush()


def usage(input_tokens: int, output_tokens: int) -> dict[str, int]:
    return {"input": input_tokens, "output": output_tokens, "total": input_tokens + output_tokens}
