"""Azure OpenAI chat model for the agent (Azure AI Foundry deployment, v1 API)."""

from __future__ import annotations

import ssl
from collections.abc import Callable, Sequence
from typing import Any

import httpx2
import openai
import truststore
from azure.identity import DefaultAzureCredential, get_bearer_token_provider

from maguta import observe
from maguta.agent.lookup import ModelTurn, ToolCallRecord
from maguta.config import Settings

COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"


class ModelNotConfiguredError(RuntimeError):
    """The Azure OpenAI endpoint, key or deployment is missing from the settings."""


def credential(settings: Settings) -> str | Callable[[], str] | None:
    """The API key, or with ``azure_openai_use_identity`` a Microsoft Entra token provider.

    In Azure the token comes from the app's managed identity (``AZURE_CLIENT_ID`` names a
    user assigned one), so no key is stored anywhere; locally it is the Azure CLI login.
    """
    if settings.azure_openai_use_identity:
        return get_bearer_token_provider(DefaultAzureCredential(), COGNITIVE_SCOPE)
    key = settings.azure_openai_api_key
    return key.get_secret_value() if key else None


def content_filtered(exc: openai.BadRequestError) -> str | None:
    """The content filter's reason when ``exc`` is an Azure content filter block, else None."""

    def find(node: Any) -> str | None:
        if isinstance(node, dict):
            if node.get("code") == "content_filter":
                return str(node.get("message") or "content filter")
            node = list(node.values())
        if isinstance(node, list):
            for child in node:
                if (found := find(child)) is not None:
                    return found
        return None

    return find(exc.body)


def _missing(what: str) -> ModelNotConfiguredError:
    return ModelNotConfiguredError(
        "set MAGUTA_AZURE_OPENAI_ENDPOINT, MAGUTA_AZURE_OPENAI_API_KEY (or "
        f"MAGUTA_AZURE_OPENAI_USE_IDENTITY=true) and MAGUTA_AZURE_OPENAI_{what}_DEPLOYMENT in .env"
    )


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
        key = credential(settings)
        deployment = settings.azure_openai_chat_deployment
        if not (endpoint and key and deployment):
            raise _missing("CHAT")
        verify: ssl.SSLContext | bool = (
            truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            if settings.use_system_trust_store
            else True
        )
        self._client = openai.OpenAI(
            base_url=endpoint.rstrip("/") + "/openai/v1/",
            api_key=key,
            http_client=openai.DefaultHttpxClient(
                verify=verify, timeout=settings.http_timeout_s, transport=transport
            ),
            max_retries=max_retries,  # rate limits (429) back off and retry
        )
        self.name = f"azure-openai:{deployment}"
        self._deployment = deployment
        self._temperature: float | None = temperature
        self.temperature_note = f"{temperature:g}"
        self.api = "chat"  # becomes "responses" for deployments that need it

    def complete(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> ModelTurn:
        """One model turn, traced as a Langfuse generation when tracing is on."""
        with observe.span(
            "model", as_type="generation", model=self._deployment, input=list(messages)
        ) as gen:
            turn = self._complete(messages, tools)
            gen.update(
                output=turn.content
                or [{"tool": c.name, "arguments": c.arguments} for c in turn.tool_calls],
                usage_details=observe.usage(turn.input_tokens, turn.output_tokens),
                # the model name (not the deployment's) lets Langfuse price the call
                model=turn.model or None,
                metadata={
                    "api": self.api,
                    "deployment": self._deployment,
                    "temperature": self.temperature_note,
                },
            )
        return turn

    def _complete(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> ModelTurn:
        if self.api == "responses":
            return self._respond(messages, tools)
        try:
            response = self._create(messages, tools)
        except openai.BadRequestError as exc:
            if reason := content_filtered(exc):
                return ModelTurn(content=None, blocked=reason, model=self._deployment)
            if "/v1/responses" in str(exc):
                # Reasoning models take function tools only through the Responses API.
                self.api = "responses"
                return self._respond(messages, tools)
            if self._temperature is None or "temperature" not in str(exc):
                raise
            # Some models (reasoning models) accept only their default temperature.
            self._temperature = None
            self.temperature_note = "default (the deployment refuses a set temperature)"
            return self._complete(messages, tools)
        message = response.choices[0].message
        calls = tuple(
            ToolCallRecord(c.id, c.function.name, c.function.arguments)
            for c in message.tool_calls or ()
            if c.type == "function"
        )
        u = response.usage
        return ModelTurn(
            content=message.content,
            tool_calls=calls,
            tokens=u.total_tokens if u else 0,
            input_tokens=u.prompt_tokens if u else 0,
            output_tokens=u.completion_tokens if u else 0,
            model=response.model or "",
        )

    def _create(self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]) -> Any:
        return self._client.chat.completions.create(
            model=self._deployment,
            messages=list(messages),  # type: ignore[arg-type]
            tools=list(tools) if tools else openai.omit,  # type: ignore[arg-type]
            temperature=self._temperature if self._temperature is not None else openai.omit,
        )

    def _respond(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> ModelTurn:
        """The same turn through the Responses API: messages and tool calls map one to one."""
        converted: Any = [responses_tool(t) for t in tools] if tools else openai.omit
        try:
            response = self._client.responses.create(
                model=self._deployment,
                input=responses_input(messages),  # type: ignore[arg-type]
                tools=converted,
                temperature=self._temperature if self._temperature is not None else openai.omit,
            )
        except openai.BadRequestError as exc:
            if reason := content_filtered(exc):
                return ModelTurn(content=None, blocked=reason, model=self._deployment)
            if self._temperature is None or "temperature" not in str(exc):
                raise
            self._temperature = None
            self.temperature_note = "default (the deployment refuses a set temperature)"
            return self._respond(messages, tools)
        calls, texts = [], []
        for item in response.output:
            if item.type == "function_call":
                calls.append(ToolCallRecord(item.call_id, item.name, item.arguments))
            elif item.type == "message":
                texts += [c.text for c in item.content if c.type == "output_text"]
        u = response.usage
        return ModelTurn(
            content="".join(texts) or None,
            tool_calls=tuple(calls),
            tokens=u.total_tokens if u else 0,
            input_tokens=u.input_tokens if u else 0,
            output_tokens=u.output_tokens if u else 0,
            model=response.model or "",
        )


def responses_tool(tool: dict[str, Any]) -> dict[str, Any]:
    """A chat completions function tool as a Responses API tool."""
    fn = tool["function"]
    return {
        "type": "function",
        "name": fn["name"],
        "description": fn.get("description", ""),
        "parameters": fn.get("parameters", {}),
    }


def responses_input(messages: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Chat messages as Responses API input items."""
    items: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": m["tool_call_id"],
                    "output": m["content"],
                }
            )
            continue
        if m.get("content"):
            items.append({"role": m["role"], "content": m["content"]})
        for c in m.get("tool_calls") or ():
            items.append(
                {
                    "type": "function_call",
                    "call_id": c["id"],
                    "name": c["function"]["name"],
                    "arguments": c["function"]["arguments"],
                }
            )
    return items


class AzureEmbedder:
    """An Azure OpenAI embedding deployment (text-embedding-3), vectors of ``dimensions``."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
        # Embeddings may live on another resource than the chat model (e.g. an open weights
        # chat deployment in AI Foundry, embeddings on Azure OpenAI), with their own key.
        endpoint = settings.azure_openai_embedding_endpoint or settings.azure_openai_endpoint
        own_key = settings.azure_openai_embedding_api_key
        key = own_key.get_secret_value() if own_key else credential(settings)
        deployment = settings.azure_openai_embedding_deployment
        if not (endpoint and key and deployment):
            raise _missing("EMBEDDING")
        verify: ssl.SSLContext | bool = (
            truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            if settings.use_system_trust_store
            else True
        )
        self._client = openai.OpenAI(
            base_url=endpoint.rstrip("/") + "/openai/v1/",
            api_key=key,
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
