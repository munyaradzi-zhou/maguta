"""Azure OpenAI chat model for the agent (Azure AI Foundry deployment, v1 API)."""

from __future__ import annotations

import ssl
from collections.abc import Sequence
from typing import Any

import httpx2
import openai
import truststore

from maguta.agent.lookup import ModelTurn, ToolCallRecord
from maguta.config import Settings


class ModelNotConfiguredError(RuntimeError):
    """The Azure OpenAI endpoint, key or deployment is missing from the settings."""


class AzureChat:
    """One deployment of an Azure OpenAI chat model, called with tool definitions."""

    def __init__(
        self,
        settings: Settings,
        temperature: float = 0.0,
        transport: httpx2.BaseTransport | None = None,
        max_retries: int = 2,
    ) -> None:
        endpoint = settings.azure_openai_endpoint
        key = settings.azure_openai_api_key
        deployment = settings.azure_openai_chat_deployment
        if not (endpoint and key and deployment):
            msg = (
                "set MAGUTA_AZURE_OPENAI_ENDPOINT, MAGUTA_AZURE_OPENAI_API_KEY and "
                "MAGUTA_AZURE_OPENAI_CHAT_DEPLOYMENT in .env"
            )
            raise ModelNotConfiguredError(msg)
        verify: ssl.SSLContext | bool = (
            truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            if settings.use_system_trust_store
            else True
        )
        self._client = openai.OpenAI(
            base_url=endpoint.rstrip("/") + "/openai/v1/",
            api_key=key.get_secret_value(),
            http_client=openai.DefaultHttpxClient(
                verify=verify, timeout=settings.http_timeout_s, transport=transport
            ),
            max_retries=max_retries,  # rate limits (429) back off and retry
        )
        self.name = f"azure-openai:{deployment}"
        self._deployment = deployment
        self._temperature = temperature

    def complete(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> ModelTurn:
        response = self._client.chat.completions.create(
            model=self._deployment,
            messages=list(messages),  # type: ignore[arg-type]
            tools=list(tools) if tools else openai.omit,  # type: ignore[arg-type]
            temperature=self._temperature,
        )
        message = response.choices[0].message
        calls = tuple(
            ToolCallRecord(c.id, c.function.name, c.function.arguments)
            for c in message.tool_calls or ()
            if c.type == "function"
        )
        tokens = response.usage.total_tokens if response.usage else 0
        return ModelTurn(content=message.content, tool_calls=calls, tokens=tokens)


class AzureEmbedder:
    """An Azure OpenAI embedding deployment (text-embedding-3), vectors of ``dimensions``."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
        endpoint = settings.azure_openai_endpoint
        key = settings.azure_openai_api_key
        deployment = settings.azure_openai_embedding_deployment
        if not (endpoint and key and deployment):
            msg = (
                "set MAGUTA_AZURE_OPENAI_ENDPOINT, MAGUTA_AZURE_OPENAI_API_KEY and "
                "MAGUTA_AZURE_OPENAI_EMBEDDING_DEPLOYMENT in .env"
            )
            raise ModelNotConfiguredError(msg)
        verify: ssl.SSLContext | bool = (
            truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            if settings.use_system_trust_store
            else True
        )
        self._client = openai.OpenAI(
            base_url=endpoint.rstrip("/") + "/openai/v1/",
            api_key=key.get_secret_value(),
            http_client=openai.DefaultHttpxClient(
                verify=verify, timeout=settings.http_timeout_s, transport=transport
            ),
        )
        self._deployment = deployment
        self.dimensions = settings.embedding_dimensions
        self.name = f"azure-openai:{deployment}@{self.dimensions}"
        self.tokens = 0

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        response = self._client.embeddings.create(
            model=self._deployment, input=list(texts), dimensions=self.dimensions
        )
        self.tokens += response.usage.total_tokens
        return [d.embedding for d in sorted(response.data, key=lambda d: d.index)]
