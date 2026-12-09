"""Provider system tests: routing and the OpenAI-compatible adapter."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.providers.base import AIProvider
from app.providers.openai_compatible import (
    OpenAICompatibleProvider,
    ProviderError,
)
from app.providers.routing import RoutingError, RoutingTable

ROUTING_CONFIG: dict[str, Any] = {
    "routing": {
        "vision_analysis": {
            "primary": "local_qwen_vl",
            "fallback": "cloud_gemini",
            "require_user_approval": True,
        },
        "segmentation": {"primary": "local_sam2", "fallback": "none"},
    }
}


class TestRouting:
    def test_resolve_primary_and_fallback(self) -> None:
        table = RoutingTable.from_config(ROUTING_CONFIG)
        assert table.resolve("vision_analysis") == ["local_qwen_vl", "cloud_gemini"]
        assert table.resolve("segmentation") == ["local_sam2"]

    def test_disabled_provider_is_skipped(self) -> None:
        table = RoutingTable.from_config(ROUTING_CONFIG, disabled_providers=frozenset({"local_qwen_vl"}))
        assert table.resolve("vision_analysis") == ["cloud_gemini"]

    def test_all_providers_disabled_raises(self) -> None:
        table = RoutingTable.from_config(
            ROUTING_CONFIG, disabled_providers=frozenset({"local_sam2"})
        )
        with pytest.raises(RoutingError):
            table.resolve("segmentation")

    def test_unknown_capability_raises(self) -> None:
        with pytest.raises(RoutingError):
            RoutingTable.from_config(ROUTING_CONFIG).resolve("nope")

    def test_approval_flag(self) -> None:
        table = RoutingTable.from_config(ROUTING_CONFIG)
        assert table.requires_approval("vision_analysis")
        assert not table.requires_approval("segmentation")

    def test_route_requires_primary(self) -> None:
        with pytest.raises(RoutingError):
            RoutingTable.from_config({"routing": {"x": {"fallback": "y"}}})

    def test_non_object_config_raises_instead_of_attribute_error(self) -> None:
        for data in ([], "routing", None, 5):
            with pytest.raises(RoutingError):
                RoutingTable.from_config(data)  # type: ignore[arg-type]


class FakeTransport:
    def __init__(self, responses: dict[str, tuple[int, bytes]]) -> None:
        self.responses = responses
        self.requests: list[tuple[str, str, bytes | None]] = []

    def request(self, method: str, url: str, headers, body: bytes | None = None):
        self.requests.append((method, url, body))
        return self.responses.get(f"{method} {url}", (404, b"not found"))


def run(coro):
    return asyncio.run(coro)


class TestOpenAICompatibleProvider:
    def make_provider(self, responses) -> OpenAICompatibleProvider:
        return OpenAICompatibleProvider(
            provider_id="local_lmstudio",
            base_url="http://127.0.0.1:1234/v1",
            transport=FakeTransport(responses),
        )

    def test_adapter_satisfies_ai_provider_protocol(self) -> None:
        # Annotated assignment: a type checker catches future drift between
        # the protocol and the adapter; the assert checks it at runtime.
        provider: AIProvider = self.make_provider({})
        assert isinstance(provider, AIProvider)
        assert provider.id == "local_lmstudio"
        assert isinstance(provider.capabilities, frozenset)

    def test_health_ok(self) -> None:
        provider = self.make_provider({"GET http://127.0.0.1:1234/v1/models": (200, b'{"data": []}')})
        result = run(provider.health())
        assert result == {"provider_id": "local_lmstudio", "available": True}

    def test_health_reports_down_on_error(self) -> None:
        provider = self.make_provider({})
        result = run(provider.health())
        assert result["available"] is False

    def test_list_models(self) -> None:
        provider = self.make_provider(
            {"GET http://127.0.0.1:1234/v1/models": (200, b'{"data": [{"id": "qwen3-vl"}]}')}
        )
        models = run(provider.list_models())
        assert models == [{"id": "qwen3-vl"}]

    def test_generate_sends_prompt_and_parses_content(self) -> None:
        completion = json.dumps(
            {"model": "qwen3-vl", "choices": [{"message": {"content": "hello"}}], "usage": {"tokens": 3}}
        ).encode()
        transport = FakeTransport(
            {"POST http://127.0.0.1:1234/v1/chat/completions": (200, completion)}
        )
        provider = OpenAICompatibleProvider(
            provider_id="local", base_url="http://127.0.0.1:1234/v1", transport=transport
        )

        response = run(
            provider.generate(
                "llm.chat",
                "qwen3-vl",
                {"prompt": "Say hello"},
                {"temperature": 0.1},
            )
        )

        assert response.content == "hello"
        assert response.provider_id == "local"
        _, url, body = transport.requests[0]
        payload = json.loads(body)
        assert url.endswith("/chat/completions")
        assert payload["messages"] == [{"role": "user", "content": "Say hello"}]
        assert payload["temperature"] == 0.1

    def test_generate_rejects_unsupported_capability(self) -> None:
        provider = self.make_provider({})
        with pytest.raises(ProviderError):
            run(provider.generate("audio.transcribe", "m", {"prompt": "x"}))

    def test_generate_rejects_missing_prompt(self) -> None:
        provider = self.make_provider({})
        with pytest.raises(ProviderError):
            run(provider.generate("llm.chat", "m", {}))

    def test_generate_raises_on_invalid_completion(self) -> None:
        provider = self.make_provider(
            {"POST http://127.0.0.1:1234/v1/chat/completions": (200, b'{"choices": []}')}
        )
        with pytest.raises(ProviderError):
            run(provider.generate("llm.chat", "m", {"prompt": "x"}))

    def test_generate_raises_on_http_error(self) -> None:
        provider = self.make_provider({})
        with pytest.raises(ProviderError):
            run(provider.generate("llm.chat", "m", {"prompt": "x"}))

    def test_transport_failure_is_a_provider_error(self) -> None:
        class BrokenTransport:
            def request(self, *args, **kwargs):
                raise OSError("connection refused")

        provider = OpenAICompatibleProvider(
            provider_id="local",
            base_url="http://127.0.0.1:1/v1",
            transport=BrokenTransport(),
        )
        with pytest.raises(ProviderError, match="transport failed"):
            run(provider.list_models())

    def test_health_reports_transport_failure(self) -> None:
        class BrokenTransport:
            def request(self, *args, **kwargs):
                raise OSError("connection refused")

        provider = OpenAICompatibleProvider(
            provider_id="local",
            base_url="http://127.0.0.1:1/v1",
            transport=BrokenTransport(),
        )
        health = run(provider.health())
        assert health["available"] is False
        assert "transport failed" in health["error"]
