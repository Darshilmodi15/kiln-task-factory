"""Model client with a content-addressed response cache, offline replay and retry/backoff.

Every request is hashed (provider, model, prompts, sampling settings). The response is stored
under cache/llm/<aa>/<hash>.json and committed to the repo, so the full pipeline can be
re-run offline (FACTORY_LLM_MODE=replay) with identical results and no API key.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .config import LLMConfig, RoleConfig

USER_AGENT = "click-task-factory/0.1"
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class CacheMiss(RuntimeError):
    """Raised in replay mode when a request has no cached response."""


class LLMError(RuntimeError):
    pass


def normalize_for_cache_key(text: str) -> str:
    """Strip non-deterministic pytest timings, temp paths, and memory addresses from cache keys."""
    text = re.sub(r"\bin \d+\.\d+s\b", "in <TIME>s", text)
    text = re.sub(r"/tmp/pytest-of-[^\s'\"/]+/pytest-\d+", "/tmp/pytest", text)
    text = re.sub(r"\bat 0x[0-9a-fA-F]+\b", "at 0xADDR", text)
    return text


def request_key(role: RoleConfig, system: str, prompt: str, *, cache_salt: str | None = None) -> str:
    payload = {
        "provider": role.provider,
        "base_url": role.base_url,
        "model": role.model,
        "temperature": role.temperature,
        "max_output_tokens": role.max_output_tokens,
        "reasoning_effort": role.reasoning_effort,
        "system": system,
        "prompt": normalize_for_cache_key(prompt),
    }
    if cache_salt is not None:
        payload["cache_salt"] = cache_salt
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(blob).hexdigest()


class LLMClient:
    def __init__(self, cfg: LLMConfig, log=print):
        self.cfg = cfg
        self.log = log
        self.stats = {"cache_hits": 0, "api_calls": 0, "retries": 0}

    # ---- public -------------------------------------------------------------------------
    def complete(
        self,
        role_name: str,
        prompt: str,
        system: str = "",
        *,
        temperature_override: float | None = None,
        cache_salt: str | None = None,
    ) -> str:
        role = self.cfg.roles[role_name]
        if temperature_override is not None:
            from dataclasses import replace as _dc_replace

            role = _dc_replace(role, temperature=temperature_override)
        key = request_key(role, system, prompt, cache_salt=cache_salt)
        path = self._cache_path(key)

        if self.cfg.mode != "refresh" and path.exists():
            self.stats["cache_hits"] += 1
            return json.loads(path.read_text())["response"]

        if self.cfg.mode == "replay":
            raise CacheMiss(
                f"replay mode: no cached response for role={role_name} key={key[:12]} "
                f"(expected {path.relative_to(self.cfg.cache_dir.parent.parent)})"
            )

        text, usage = self._call_with_retry(role, system, prompt)
        self.stats["api_calls"] += 1
        self._write_cache(path, key, role, system, prompt, text, usage=usage)
        return text

    # ---- cache --------------------------------------------------------------------------
    def _cache_path(self, key: str) -> Path:
        return self.cfg.cache_dir / key[:2] / f"{key}.json"

    def _write_cache(self, path, key, role, system, prompt, text, usage: dict | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        role_info = {k: v for k, v in asdict(role).items() if k != "api_key_env"}
        record = {
            "key": key,
            "role": role_info,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "system": system,
            "prompt": prompt,
            "response": text,
        }
        if usage:
            record["usage"] = usage
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False))
        tmp.replace(path)

    # ---- network ------------------------------------------------------------------------
    def _call_with_retry(self, role: RoleConfig, system: str, prompt: str) -> tuple[str, dict | None]:
        api_key = os.environ.get(role.api_key_env)
        if not api_key:
            raise LLMError(
                f"environment variable {role.api_key_env} is not set "
                f"(needed for role '{role.name}'); or run with FACTORY_LLM_MODE=replay"
            )
        url, headers, body = self._build_request(role, system, prompt, api_key)

        delay = self.cfg.initial_backoff_sec
        for attempt in range(self.cfg.max_retries + 1):
            try:
                raw = self._post(url, headers, body)
                return self._parse_response(role, raw), self._parse_usage(role, raw)
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")[:500]
                if e.code not in RETRYABLE_STATUS or attempt == self.cfg.max_retries or _exceeds_tpm_limit(detail):
                    raise LLMError(f"{role.provider} HTTP {e.code}: {detail}") from e
                wait = _retry_after(e) or delay
                err_note = f"HTTP {e.code}"
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == self.cfg.max_retries:
                    raise LLMError(f"{role.provider} network error: {e}") from e
                wait = delay
                err_note = str(e)[:80]
            wait = min(wait, self.cfg.max_backoff_sec) * (1 + random.uniform(0, 0.25))
            self.stats["retries"] += 1
            self.log(
                f"  [llm] {role.name}: {err_note}; retry {attempt + 1}/{self.cfg.max_retries} in {wait:.1f}s"
            )
            time.sleep(wait)
            delay = min(delay * 2, self.cfg.max_backoff_sec)
        raise LLMError("unreachable")

    def list_models(self, role_name: str) -> list[str]:
        role = self.cfg.roles[role_name]
        api_key = os.environ.get(role.api_key_env)
        if not api_key:
            raise LLMError(f"environment variable {role.api_key_env} is not set")
        if role.provider == "gemini":
            base = (role.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            url = f"{base}/models?pageSize=100"
            headers = {"x-goog-api-key": api_key, "User-Agent": USER_AGENT}
            raw = self._get(url, headers)
            models = []
            for m in raw.get("models", []):
                methods = m.get("supportedGenerationMethods") or []
                if methods and "generateContent" not in methods:
                    continue
                name = m.get("name", "")
                models.append(name.removeprefix("models/"))
            return sorted(models)
        if role.provider == "openai_compat":
            if not role.base_url:
                raise LLMError(f"role '{role.name}': openai_compat needs base_url")
            url = role.base_url.rstrip("/") + "/models"
            headers = {"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT}
            raw = self._get(url, headers)
            return sorted(m["id"] for m in raw.get("data", []) if "id" in m)
        if role.provider == "bedrock_converse":
            base = (role.base_url or "https://bedrock.us-east-1.amazonaws.com").rstrip("/")
            url = f"{base}/inference-profiles?maxResults=100"
            headers = {"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT}
            raw = self._get(url, headers)
            return sorted(
                p["inferenceProfileId"]
                for p in raw.get("inferenceProfileSummaries", [])
                if "inferenceProfileId" in p
            )
        if role.provider == "anthropic":
            base = _anthropic_v1_base(role.base_url)
            url = f"{base}/models"
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "User-Agent": USER_AGENT,
            }
            raw = self._get(url, headers)
            return sorted(m["id"] for m in raw.get("data", []) if "id" in m)
        raise LLMError(f"unknown provider {role.provider!r}")

    def _get(self, url: str, headers: dict) -> dict:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout_sec) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            raise LLMError(f"GET {url} HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise LLMError(f"GET {url} network error: {e}") from e

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(), headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=self.cfg.timeout_sec) as resp:
            return json.loads(resp.read().decode())

    @staticmethod
    def _build_request(role: RoleConfig, system: str, prompt: str, api_key: str):
        if role.provider == "gemini":
            base = (role.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            url = f"{base}/models/{role.model}:generateContent"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "User-Agent": USER_AGENT,
            }
            gen_cfg: dict = {
                "temperature": role.temperature,
                "maxOutputTokens": role.max_output_tokens,
            }
            if role.reasoning_effort == "low":
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 1024}
            elif role.reasoning_effort == "none":
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
            body = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            }
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
            return url, headers, body

        if role.provider == "openai_compat":
            if not role.base_url:
                raise LLMError(f"role '{role.name}': openai_compat needs base_url")
            url = role.base_url.rstrip("/") + "/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": USER_AGENT,
            }
            messages = ([{"role": "system", "content": system}] if system else []) + [
                {"role": "user", "content": prompt}
            ]
            body = {
                "model": role.model,
                "messages": messages,
                "temperature": role.temperature,
                "max_tokens": role.max_output_tokens,
            }
            if role.reasoning_effort:
                body["reasoning_effort"] = role.reasoning_effort
            return url, headers, body

        if role.provider == "bedrock_converse":
            base = (role.base_url or "https://bedrock-runtime.us-east-1.amazonaws.com").rstrip("/")
            enc_model = urllib.parse.quote(role.model, safe="")
            url = f"{base}/model/{enc_model}/converse"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": USER_AGENT,
            }
            body: dict = {
                "messages": [{"role": "user", "content": [{"text": prompt}]}],
                "inferenceConfig": {
                    "maxTokens": role.max_output_tokens,
                    "temperature": role.temperature,
                },
            }
            if system:
                body["system"] = [{"text": system}]
            return url, headers, body

        if role.provider == "anthropic":
            base = _anthropic_v1_base(role.base_url)
            url = f"{base}/messages"
            headers = {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "User-Agent": USER_AGENT,
            }
            body = {
                "model": role.model,
                "max_tokens": role.max_output_tokens,
                "messages": [{"role": "user", "content": prompt}],
            }
            if role.temperature is not None and role.temperature >= 0.0:
                body["temperature"] = role.temperature
            if system:
                body["system"] = system
            return url, headers, body

        raise LLMError(f"unknown provider {role.provider!r}")

    @staticmethod
    def _parse_usage(role: RoleConfig, raw: dict) -> dict | None:
        if role.provider == "gemini":
            u = raw.get("usageMetadata")
            if isinstance(u, dict):
                return {
                    "prompt_tokens": u.get("promptTokenCount"),
                    "completion_tokens": u.get("candidatesTokenCount"),
                    "total_tokens": u.get("totalTokenCount"),
                }
        elif role.provider == "anthropic":
            u = raw.get("usage")
            if isinstance(u, dict):
                inp = u.get("input_tokens")
                out = u.get("output_tokens")
                return {
                    "prompt_tokens": inp,
                    "completion_tokens": out,
                    "total_tokens": (inp + out) if (isinstance(inp, int) and isinstance(out, int)) else None,
                }
        elif role.provider == "bedrock_converse":
            u = raw.get("usage")
            if isinstance(u, dict):
                return {
                    "prompt_tokens": u.get("inputTokens"),
                    "completion_tokens": u.get("outputTokens"),
                    "total_tokens": u.get("totalTokens"),
                }
        else:
            u = raw.get("usage")
            if isinstance(u, dict):
                return {
                    "prompt_tokens": u.get("prompt_tokens"),
                    "completion_tokens": u.get("completion_tokens"),
                    "total_tokens": u.get("total_tokens"),
                }
        return None

    @staticmethod
    def _parse_response(role: RoleConfig, raw: dict) -> str:
        try:
            if role.provider == "gemini":
                parts = raw["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts)
            elif role.provider == "anthropic":
                blocks = raw["content"]
                text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
            elif role.provider == "bedrock_converse":
                blocks = raw["output"]["message"]["content"]
                text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
            else:
                msg = raw["choices"][0]["message"]
                text = msg.get("content") or msg.get("reasoning_content") or ""
            if not isinstance(text, str) or not text.strip():
                raise LLMError(f"empty {role.provider} response: {json.dumps(raw)[:500]}")
            return text
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"unexpected {role.provider} response: {json.dumps(raw)[:500]}") from e


def _anthropic_v1_base(base_url: str | None) -> str:
    """Normalize an Anthropic base URL to end with a single `/v1` segment."""
    base = (base_url or "https://api.anthropic.com/v1").rstrip("/")
    return base if base.endswith("/v1") else f"{base}/v1"


def _exceeds_tpm_limit(detail: str) -> bool:
    """Detect Groq/OpenAI 429/413 errors where a single request exceeds the per-minute ceiling."""
    import re

    m = re.search(r"Limit\s+(\d+),\s*Requested\s+(\d+)", detail)
    return bool(m and int(m.group(2)) > int(m.group(1)))


def _retry_after(e: urllib.error.HTTPError) -> float | None:
    value = e.headers.get("Retry-After") if e.headers else None
    try:
        return float(value) if value else None
    except ValueError:
        return None
