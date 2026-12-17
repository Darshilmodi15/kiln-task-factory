"""Pluggable RepoAdapter registry supporting Python (Click), TypeScript (Zod), and C++ (JsonCpp)."""

from __future__ import annotations

from .base import RepoAdapter, RepoAdapterSpec
from .click_python import ClickPythonAdapter
from .jsoncpp_cpp import JsonCppAdapter
from .zod_typescript import ZodTypeScriptAdapter

ADAPTER_REGISTRY: dict[str, type[RepoAdapter]] = {
    "pallets/click": ClickPythonAdapter,
    "colinhacks/zod": ZodTypeScriptAdapter,
    "open-source-parsers/jsoncpp": JsonCppAdapter,
}


def get_adapter(repo_name: str) -> RepoAdapter:
    cls = ADAPTER_REGISTRY.get(repo_name)
    if cls is None:
        supported = ", ".join(sorted(ADAPTER_REGISTRY))
        raise KeyError(f"no RepoAdapter registered for {repo_name!r} (supported: {supported})")
    return cls()


__all__ = [
    "ADAPTER_REGISTRY",
    "ClickPythonAdapter",
    "JsonCppAdapter",
    "RepoAdapter",
    "RepoAdapterSpec",
    "ZodTypeScriptAdapter",
    "get_adapter",
]
