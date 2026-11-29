# -*- coding: utf-8 -*-
"""Tests for the LLM routing diagnostic script."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.check_llm_routing import _redact_url, _suggest_routes

pytestmark = pytest.mark.unit


def test_redact_url_drops_credentials_query_and_fragment() -> None:
    assert (
        _redact_url("https://user:pass@example.com:8443/v1?token=secret#fragment")
        == "https://example.com:8443/v1"
    )


def test_redact_url_handles_empty_and_non_url_values() -> None:
    assert _redact_url("") == "<empty>"
    assert _redact_url("not-a-url") == "<configured>"


def test_suggest_routes_matches_model_tail() -> None:
    routes = ["deepseek/deepseek-v4-flash", "openai/gpt-5.5"]
    assert _suggest_routes("deepseek-flash", routes) == ["deepseek/deepseek-v4-flash"]
    assert _suggest_routes("openai/deepseek-flash", routes) == ["deepseek/deepseek-v4-flash"]


def test_suggest_routes_returns_exact_match_and_limits_unknown_fallbacks() -> None:
    routes = ["deepseek/deepseek-v4-flash", "deepseek/deepseek-v4-pro"]
    assert _suggest_routes("deepseek/deepseek-v4-flash", routes) == ["deepseek/deepseek-v4-flash"]
    assert _suggest_routes("unknown/model", routes) == routes


def test_check_llm_routing_runs_from_repo_root(tmp_path: Path) -> None:
    """Regression: `python scripts/check_llm_routing.py` must find the repo `src` package."""
    repo_root = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "ENV_FILE": str(tmp_path / "missing.env"),
        "STOCK_LIST": "600519",
        "LLM_CHANNELS": "deepseek",
        "LLM_DEEPSEEK_PROTOCOL": "deepseek",
        "LLM_DEEPSEEK_BASE_URL": "https://api.deepseek.com",
        "LLM_DEEPSEEK_API_KEY": "sk-test-1234567890",
        "LLM_DEEPSEEK_MODELS": "deepseek-v4-flash",
        "LITELLM_MODEL": "deepseek/deepseek-v4-flash",
        "AGENT_LITELLM_MODEL": "deepseek/deepseek-v4-flash",
        "LITELLM_FALLBACK_MODELS": "",
    }
    result = subprocess.run(
        [sys.executable, "scripts/check_llm_routing.py"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ModuleNotFoundError" not in result.stderr
    assert "✅ LLM 模型路由预检通过" in result.stdout
