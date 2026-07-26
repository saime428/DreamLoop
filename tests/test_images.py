from __future__ import annotations

import base64
import json

import httpx
import pytest

import dreamloop.images as images
from dreamloop.images import (
    OpenAICompatibleImageGenerator,
    build_image_generator,
    save_image_config,
    save_image_secret,
)
# Importing under the original name would make pytest collect it as a test.
from dreamloop.images import test_image_provider_connection as probe_connection


class FakeResponse:
    def __init__(self, payload=None, content: bytes = b""):
        self._payload = payload
        self.content = content

    def raise_for_status(self) -> None:
        pass

    def json(self):
        return self._payload


def _generator() -> OpenAICompatibleImageGenerator:
    return OpenAICompatibleImageGenerator(
        base_url="https://images.example/v1/",
        model="img-model",
        api_key="img-key",
    )


def test_generate_decodes_b64_payload(monkeypatch):
    calls = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["url"] = url
        calls["headers"] = headers
        calls["json"] = json
        return FakeResponse(
            {"data": [{"b64_json": base64.b64encode(b"png-bytes").decode("ascii")}]}
        )

    monkeypatch.setattr(images.httpx, "post", fake_post)

    assert _generator().generate("a moonlit door") == b"png-bytes"
    assert calls["url"] == "https://images.example/v1/images/generations"
    assert calls["headers"]["Authorization"] == "Bearer img-key"
    assert calls["json"]["model"] == "img-model"
    assert calls["json"]["prompt"] == "a moonlit door"


def test_generate_falls_back_to_url_download(monkeypatch):
    downloaded = {}

    def fake_get(url, timeout=None):
        downloaded["url"] = url
        return FakeResponse(content=b"downloaded-bytes")

    monkeypatch.setattr(
        images.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse({"data": [{"url": "https://cdn.example/image.png"}]}),
    )
    monkeypatch.setattr(images.httpx, "get", fake_get)

    assert _generator().generate("prompt") == b"downloaded-bytes"
    assert downloaded["url"] == "https://cdn.example/image.png"


@pytest.mark.parametrize("payload", [{}, {"data": []}, {"data": [{}]}])
def test_generate_raises_when_no_image_data(monkeypatch, payload):
    monkeypatch.setattr(images.httpx, "post", lambda *args, **kwargs: FakeResponse(payload))

    with pytest.raises(RuntimeError, match="no image data"):
        _generator().generate("prompt")


def test_build_image_generator_returns_none_when_not_ready(tmp_path):
    assert build_image_generator(tmp_path) is None

    save_image_config(tmp_path, provider="local_comfyui", base_url="http://127.0.0.1:8188")
    assert build_image_generator(tmp_path) is None


def test_build_image_generator_builds_cloud_generator(tmp_path, monkeypatch):
    monkeypatch.delenv("IMAGE_API_KEY", raising=False)
    save_image_config(
        tmp_path,
        provider="cloud_openai_compatible",
        model="img-model",
        base_url="https://images.example/v1",
    )
    save_image_secret(tmp_path, "img-secret")

    generator = build_image_generator(tmp_path)

    assert isinstance(generator, OpenAICompatibleImageGenerator)
    assert generator.provider == "cloud_openai_compatible"
    assert generator.base_url == "https://images.example/v1"
    assert generator.model == "img-model"
    assert generator.api_key == "img-secret"


def test_probe_reports_local_card_mode(tmp_path):
    assert "local visual cards" in probe_connection(tmp_path)


def test_probe_requires_comfyui_base_url(tmp_path):
    config_dir = tmp_path / ".dreamloop"
    config_dir.mkdir(parents=True)
    (config_dir / "config.json").write_text(
        json.dumps({"image": {"provider": "local_comfyui", "base_url": ""}}),
        encoding="utf-8",
    )

    assert "needs a base URL" in probe_connection(tmp_path)


def test_probe_reports_reachable_comfyui_without_workflow(tmp_path, monkeypatch):
    save_image_config(tmp_path, provider="local_comfyui", base_url="http://127.0.0.1:8188/")
    seen = {}

    def fake_get(url, timeout=None):
        seen["url"] = url
        return FakeResponse({})

    monkeypatch.setattr(images.httpx, "get", fake_get)

    message = probe_connection(tmp_path)

    assert seen["url"] == "http://127.0.0.1:8188/system_stats"
    assert "reachable" in message
    assert "workflow" in message


def test_probe_reports_unreachable_comfyui(tmp_path, monkeypatch):
    save_image_config(tmp_path, provider="local_comfyui", base_url="http://127.0.0.1:8188")

    def fake_get(url, timeout=None):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(images.httpx, "get", fake_get)

    assert "not responding" in probe_connection(tmp_path)


def test_probe_reports_cloud_provider_status(tmp_path, monkeypatch):
    monkeypatch.delenv("IMAGE_API_KEY", raising=False)
    save_image_config(
        tmp_path,
        provider="cloud_openai_compatible",
        model="img-model",
        base_url="https://images.example/v1",
    )

    assert "needs model, base URL, and API key" in probe_connection(tmp_path)

    save_image_secret(tmp_path, "img-secret")
    assert probe_connection(tmp_path) == "cloud_openai_compatible configured with model img-model"
