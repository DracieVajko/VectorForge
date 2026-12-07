"""OpenAI-compatible provider adapter.

Works with LM Studio, Ollama (OpenAI mode), llama.cpp servers and cloud
OpenAI-compatible APIs. The transport is injectable so the adapter can be
tested without network access (docs/05, docs/15).
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(Exception):
    """The provider returned an error or an invalid response."""


class Transport(Protocol):
    """Blocking HTTP transport; adapters run it in a worker thread."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None = None,
    ) -> tuple[int, bytes]: ...


class UrllibTransport:
    """Default transport using the standard library."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None = None,
    ) -> tuple[int, bytes]:
        request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
        try:
            # Local or user-configured provider endpoint; the scheme is part
            # of the provider configuration, not untrusted input.
            with urllib.request.urlopen(request, timeout=120) as response:  # nosec B310
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()


@dataclass(frozen=True)
class ProviderResponse:
    provider_id: str
    model: str
    content: str
    usage: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


class OpenAICompatibleProvider:
    """Minimal provider for OpenAI-style chat and model endpoints."""

    def __init__(
        self,
        provider_id: str,
        base_url: str,
        transport: Transport | None = None,
        capabilities: frozenset[str] = frozenset({"llm.chat", "vision.understanding"}),
        api_key: str | None = None,
    ) -> None:
        self.id = provider_id
        self.base_url = base_url.rstrip("/")
        self.capabilities = capabilities
        self.transport: Transport = transport or UrllibTransport()
        self.api_key = api_key

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def _request(
        self, method: str, path: str, payload: Mapping[str, Any] | None = None
    ) -> tuple[int, bytes]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        return await asyncio.to_thread(
            self.transport.request, method, f"{self.base_url}{path}", self._headers(), body
        )

    async def health(self) -> dict[str, Any]:
        try:
            status, _ = await self._request("GET", "/models")
        except OSError as exc:
            return {"provider_id": self.id, "available": False, "error": str(exc)}
        return {"provider_id": self.id, "available": status == 200}

    async def list_models(self) -> list[dict[str, Any]]:
        status, body = await self._request("GET", "/models")
        if status != 200:
            raise ProviderError(f"provider {self.id!r} returned HTTP {status} while listing models")
        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            raise ProviderError(f"provider {self.id!r} returned invalid JSON") from exc
        return list(data.get("data", []))

    async def generate(
        self,
        capability: str,
        model: str,
        inputs: Mapping[str, Any],
        options: Mapping[str, Any] | None = None,
    ) -> ProviderResponse:
        if capability not in self.capabilities:
            raise ProviderError(f"provider {self.id!r} does not support {capability!r}")

        messages = inputs.get("messages")
        if messages is None:
            prompt = inputs.get("prompt")
            if not isinstance(prompt, str):
                raise ProviderError("generate requires 'messages' or a string 'prompt'")
            messages = [{"role": "user", "content": prompt}]

        payload: dict[str, Any] = {"model": model, "messages": messages}
        payload.update(dict(options or {}))

        status, body = await self._request("POST", "/chat/completions", payload)
        if status != 200:
            raise ProviderError(f"provider {self.id!r} returned HTTP {status}: {body[:300]!r}")
        try:
            data = json.loads(body)
            content = data["choices"][0]["message"]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"provider {self.id!r} returned an invalid completion") from exc

        return ProviderResponse(
            provider_id=self.id,
            model=str(data.get("model", model)),
            content=str(content),
            usage=data.get("usage", {}),
        )

    async def cancel(self, job_id: str) -> bool:
        """HTTP calls are cancelled through asyncio cancellation, not here."""
        return False
