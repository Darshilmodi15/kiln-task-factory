"""Offline tests for the cache / replay / retry logic (no network, no API key)."""

import io
import json
import urllib.error

import pytest

from factory.config import LLMConfig, RoleConfig
from factory.llm import CacheMiss, LLMClient, LLMError, request_key

ROLE = RoleConfig(name="gen", provider="openai_compat", model="m", api_key_env="FAKE_KEY",
                  base_url="http://example.invalid/v1")


def make_client(tmp_path, mode):
    cfg = LLMConfig(mode=mode, cache_dir=tmp_path / "cache", max_retries=3,
                    initial_backoff_sec=0.0, max_backoff_sec=0.0, timeout_sec=5,
                    roles={"gen": ROLE})
    return LLMClient(cfg, log=lambda *_: None)


def fake_ok(text):
    return lambda self, url, headers, body: {"choices": [{"message": {"content": text}}]}


def test_live_then_replay_identical(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_KEY", "x")
    monkeypatch.setattr(LLMClient, "_post", fake_ok("hello"))
    live = make_client(tmp_path, "live")
    assert live.complete("gen", "p", "s") == "hello"
    assert live.stats["api_calls"] == 1

    monkeypatch.delenv("FAKE_KEY")
    monkeypatch.setattr(LLMClient, "_post", lambda *a: pytest.fail("network used in replay"))
    replay = make_client(tmp_path, "replay")
    assert replay.complete("gen", "p", "s") == "hello"
    assert replay.stats == {"cache_hits": 1, "api_calls": 0, "retries": 0}


def test_replay_miss_raises(tmp_path):
    with pytest.raises(CacheMiss):
        make_client(tmp_path, "replay").complete("gen", "unseen")


def test_key_changes_with_prompt_and_model():
    other = RoleConfig(**{**ROLE.__dict__, "model": "m2"})
    assert request_key(ROLE, "s", "a") != request_key(ROLE, "s", "b")
    assert request_key(ROLE, "s", "a") != request_key(other, "s", "a")
    # Volatile pytest timings & memory addresses normalize to identical cache keys
    assert request_key(ROLE, "s", "2 failed in 1.38s at 0x7f1a2b") == request_key(
        ROLE, "s", "2 failed in 1.49s at 0xdeadbeef"
    )


def test_retry_on_429_then_success(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_KEY", "x")
    calls = {"n": 0}

    def flaky(self, url, headers, body):
        calls["n"] += 1
        if calls["n"] < 3:
            raise urllib.error.HTTPError(url, 429, "rate", {}, io.BytesIO(b"slow down"))
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(LLMClient, "_post", flaky)
    c = make_client(tmp_path, "live")
    assert c.complete("gen", "p") == "ok"
    assert c.stats["retries"] == 2


def test_non_retryable_fails_fast(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_KEY", "x")

    def bad(self, url, headers, body):
        raise urllib.error.HTTPError(url, 401, "auth", {}, io.BytesIO(b"bad key"))

    monkeypatch.setattr(LLMClient, "_post", bad)
    with pytest.raises(LLMError, match="401"):
        make_client(tmp_path, "live").complete("gen", "p")


def test_cache_file_has_no_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_KEY", "super-secret")
    monkeypatch.setattr(LLMClient, "_post", fake_ok("hi"))
    make_client(tmp_path, "live").complete("gen", "p")
    blob = "".join(p.read_text() for p in (tmp_path / "cache").rglob("*.json"))
    assert "super-secret" not in blob and "FAKE_KEY" not in blob
    assert json.loads(blob)["response"] == "hi"


def test_list_models_sets_user_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_KEY", "x")
    seen = {}

    def fake_get(self, url, headers):
        seen["url"] = url
        seen["headers"] = headers
        return {"data": [{"id": "b-model"}, {"id": "a-model"}]}

    monkeypatch.setattr(LLMClient, "_get", fake_get)
    models = make_client(tmp_path, "live").list_models("gen")
    assert models == ["a-model", "b-model"]
    assert "User-Agent" in seen["headers"]

