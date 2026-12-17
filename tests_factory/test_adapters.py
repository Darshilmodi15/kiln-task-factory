"""Tests for multi-repo RepoAdapter plugin layer, pre-synthesis novelty, and AWS Bedrock Converse client."""

from __future__ import annotations

from pathlib import Path

import pytest

from factory.adapters import (
    ADAPTER_REGISTRY,
    ClickPythonAdapter,
    JsonCppAdapter,
    ZodTypeScriptAdapter,
    get_adapter,
)
from factory.config import RoleConfig
from factory.llm import LLMClient

ROOT = Path(__file__).resolve().parent.parent


def test_adapter_registry_covers_all_three_starter_repos():
    assert set(ADAPTER_REGISTRY.keys()) == {
        "pallets/click",
        "colinhacks/zod",
        "open-source-parsers/jsoncpp",
    }
    assert isinstance(get_adapter("pallets/click"), ClickPythonAdapter)
    assert isinstance(get_adapter("colinhacks/zod"), ZodTypeScriptAdapter)
    assert isinstance(get_adapter("open-source-parsers/jsoncpp"), JsonCppAdapter)
    with pytest.raises(KeyError):
        get_adapter("unknown/repo")


def test_click_adapter_presynthesis_novelty_blocks_existing_api():
    adapter = get_adapter("pallets/click")
    local_click = ROOT / "click"
    if not local_click.is_dir():
        pytest.skip("local click clone not present")
    ok_dup, reason_dup = adapter.check_proposal_novelty(
        {
            "task_id": "click-runner-env-context",
            "module": "testing",
            "title": "Temporary environment variable context manager for CliRunner",
            "summary": "Temporarily setting and unsetting environment variables in CliRunner",
        },
        local_click,
    )
    assert not ok_dup
    assert "CliRunner(env=...)" in reason_dup

    ok_novel, _ = adapter.check_proposal_novelty(
        {
            "task_id": "click-help-table-align",
            "module": "formatting",
            "title": "Add column alignment option to HelpFormatter",
            "summary": "Allow right-aligning option help columns in HelpFormatter.",
        },
        local_click,
    )
    assert ok_novel


def test_zod_and_jsoncpp_adapters_generate_shallow_dockerfiles_and_mutation_plans(tmp_path: Path):
    zod = get_adapter("colinhacks/zod")
    zod_src = tmp_path / "packages" / "zod" / "src"
    zod_src.mkdir(parents=True)
    (zod_src / "schemas.ts").write_text("export class ZodString {}\nexport function zString() {}\n", encoding="utf-8")
    areas = zod.map_repository(tmp_path)
    assert len(areas) == 1
    assert "ZodString" in areas[0]["exports"]
    assert zod.validate_edit_paths(["packages/zod/src/schemas.ts"]) is None
    assert zod.validate_edit_paths(["../evil.ts"]) is not None
    df = zod.render_dockerfile("https://github.com/colinhacks/zod.git", "a" * 40)
    assert "--depth 1" in df and "git remote remove origin" in df
    mut = zod.mutation_config({"packages/zod/src/schemas.ts": [10, 12, 18]})
    assert mut["engine"] == "stryker-js"
    assert mut["mutate"] == ["packages/zod/src/schemas.ts:10-18"]
    ok_dup, _ = zod.check_proposal_novelty({"title": "Add safeParse helper"}, tmp_path)
    assert not ok_dup

    jcpp = get_adapter("open-source-parsers/jsoncpp")
    inc = tmp_path / "include" / "json"
    inc.mkdir(parents=True)
    (inc / "value.h").write_text("class JSON_API Value {};\n", encoding="utf-8")
    cpp_areas = jcpp.map_repository(tmp_path)
    assert len(cpp_areas) == 1 and "Value" in cpp_areas[0]["symbols"]
    assert jcpp.validate_edit_paths(["src/lib_json/json_value.cpp", "include/json/value.h"]) is None
    assert jcpp.validate_edit_paths(["CMakeLists.txt"]) is not None
    mut_cpp = jcpp.mutation_config({"src/lib_json/json_value.cpp": [42, 43]})
    assert mut_cpp["engine"] == "mull-llvm"


def test_bedrock_converse_request_response_and_usage_parsing():
    role = RoleConfig(
        name="eval_nova",
        provider="bedrock_converse",
        model="us.amazon.nova-pro-v1:0",
        api_key_env="AWS_BEARER_TOKEN_BEDROCK",
        temperature=0.0,
        max_output_tokens=2048,
    )
    url, headers, body = LLMClient._build_request(role, "Be concise.", "Hello", "dummy-token")
    assert "/model/us.amazon.nova-pro-v1%3A0/converse" in url
    assert headers["Authorization"] == "Bearer dummy-token"
    assert body["inferenceConfig"]["maxTokens"] == 2048
    assert body["system"] == [{"text": "Be concise."}]

    raw = {
        "output": {"message": {"content": [{"text": "OK"}]}},
        "usage": {"inputTokens": 12, "outputTokens": 3, "totalTokens": 15},
    }
    assert LLMClient._parse_response(role, raw) == "OK"
    assert LLMClient._parse_usage(role, raw) == {
        "prompt_tokens": 12,
        "completion_tokens": 3,
        "total_tokens": 15,
    }


def test_anthropic_messages_request_response_and_usage_parsing():
    role = RoleConfig(
        name="eval_claude",
        provider="anthropic",
        model="claude-sonnet-4-6",
        api_key_env="ANTHROPIC_API_KEY",
        temperature=0.0,
        max_output_tokens=8192,
    )
    url, headers, body = LLMClient._build_request(role, "Sys prompt", "Hello", "sk-ant-dummy")
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == "sk-ant-dummy"
    assert headers["anthropic-version"] == "2023-06-01"
    assert body["model"] == "claude-sonnet-4-6"
    assert body["max_tokens"] == 8192
    assert body["system"] == "Sys prompt"

    raw = {
        "content": [{"type": "text", "text": "OK"}],
        "usage": {"input_tokens": 100, "output_tokens": 25},
    }
    assert LLMClient._parse_response(role, raw) == "OK"
    assert LLMClient._parse_usage(role, raw) == {
        "prompt_tokens": 100,
        "completion_tokens": 25,
        "total_tokens": 125,
    }


def test_anthropic_llmsrelay_base_url_normalization():
    for base_url in (
        "https://api.llmsrelay.com",
        "https://api.llmsrelay.com/",
        "https://api.llmsrelay.com/v1",
        "https://api.llmsrelay.com/v1/",
    ):
        role = RoleConfig(
            name="llmsrelay_claude",
            provider="anthropic",
            base_url=base_url,
            model="claude-sonnet-4-6",
            api_key_env="LLMSRELAY_API_KEY",
            temperature=0.0,
            max_output_tokens=8192,
        )
        url, headers, body = LLMClient._build_request(role, "", "Hi", "YOUR_LLMSRELAY_KEY")
        assert url == "https://api.llmsrelay.com/v1/messages"
        assert headers["x-api-key"] == "YOUR_LLMSRELAY_KEY"
        assert headers["anthropic-version"] == "2023-06-01"
        assert body["model"] == "claude-sonnet-4-6"
        assert "system" not in body
