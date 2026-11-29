#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断 LLM 渠道与模型路由配置，避免模型名不匹配时静默跑完整轮分析。

输出只包含非敏感信息：渠道名、协议、模型名、Base URL 的 scheme/host/path，
以及 API Key 是否存在。不会打印 API Key、完整查询参数或 Extra Headers 的值。

退出码：
- 0：主模型配置可继续（可能存在非阻断 warning）
- 1：LITELLM_MODEL 与当前渠道/路由配置不匹配，主分析无法开始
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Iterable, List, Mapping, Sequence
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.config import get_config, get_configured_llm_models


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _redact_url(value: Any) -> str:
    """Keep scheme/host/path, drop credentials, query and fragment."""
    raw = str(value or "").strip()
    if not raw:
        return "<empty>"
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.hostname:
        return "<configured>"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{parsed.hostname}{port}{parsed.path or ''}"


def _key_status(value: Any) -> str:
    keys = _as_list(value)
    return f"已配置({len(keys)})" if keys else "未配置"


def _format_models(value: Any) -> str:
    models = _as_list(value)
    return ", ".join(models) if models else "<empty>"


def _route_names(config: Any) -> List[str]:
    return get_configured_llm_models(getattr(config, "llm_model_list", []) or [])


def _model_tokens(value: str) -> set[str]:
    return {token for token in re.split(r"[-_/.]", value.lower()) if token}


def _suggest_routes(model: str, routes: Sequence[str]) -> List[str]:
    if not model or not routes:
        return []
    route_set = set(routes)
    if model in route_set:
        return [model]
    model_tail = model.rsplit("/", 1)[-1]
    tail_matches = [route for route in routes if route.rsplit("/", 1)[-1] == model_tail]
    if tail_matches:
        return tail_matches

    model_tokens = _model_tokens(model)
    scored: List[tuple[int, str]] = []
    for route in routes:
        score = len(model_tokens & _model_tokens(route))
        if score:
            scored.append((score, route))
    if scored:
        best_score = max(score for score, _ in scored)
        return [route for score, route in scored if score == best_score][:6]

    contains = [route for route in routes if model in route or route in model]
    return contains[:6] or list(routes[:6])


def _print_channel(channel: Mapping[str, Any], index: int) -> None:
    print(f"  [{index}] channel={channel.get('name') or '<unknown>'}")
    print(f"      protocol={channel.get('protocol') or '<default>'}")
    print(f"      api_surface={channel.get('api_surface') or '<default>'}")
    print(f"      enabled={channel.get('enabled', True)}")
    print(f"      base_url={_redact_url(channel.get('base_url'))}")
    print(f"      models={_format_models(channel.get('models'))}")
    print(f"      api_key={_key_status(channel.get('api_keys'))}")
    headers = channel.get("extra_headers") or {}
    header_names = ", ".join(sorted(str(key) for key in headers)) if isinstance(headers, Mapping) else "<configured>"
    print(f"      extra_headers={header_names or '<empty>'}")


def _print_deployment(entry: Mapping[str, Any], index: int) -> None:
    params = entry.get("litellm_params") or {}
    if not isinstance(params, Mapping):
        params = {}
    print(f"  [{index}] route_name={entry.get('model_name') or '<unknown>'}")
    print(f"      wire_model={params.get('model') or '<unknown>'}")
    print(f"      api_base={_redact_url(params.get('api_base'))}")
    print(f"      api_key={_key_status(params.get('api_key'))}")
    headers = params.get("extra_headers") or {}
    header_names = ", ".join(sorted(str(key) for key in headers)) if isinstance(headers, Mapping) else "<configured>"
    print(f"      extra_headers={header_names or '<empty>'}")


def _print_issue(issue: Any) -> None:
    severity = str(getattr(issue, "severity", "info")).upper()
    field = str(getattr(issue, "field", "") or "<unknown>")
    message = str(getattr(issue, "message", "") or "")
    print(f"  [{severity}] {field}: {message}")


def _configured_models(config: Any) -> Iterable[tuple[str, str]]:
    primary = str(getattr(config, "litellm_model", "") or "").strip()
    agent = str(getattr(config, "agent_litellm_model", "") or "").strip()
    fallbacks = _as_list(getattr(config, "litellm_fallback_models", []) or [])
    if primary:
        yield "LITELLM_MODEL", primary
    if agent:
        yield "AGENT_LITELLM_MODEL", agent
    for index, model in enumerate(fallbacks, start=1):
        yield f"LITELLM_FALLBACK_MODELS[{index}]", model


def main() -> int:
    config = get_config()
    routes = _route_names(config)
    issues = list(config.validate_structured())
    source = str(getattr(config, "llm_models_source", "") or "<unknown>")

    print("=" * 64)
    print("LLM 路由诊断")
    print("=" * 64)
    print(f"配置来源: {source}")
    print(f"LLM_CHANNELS: {', '.join(getattr(config, 'llm_channel_names', []) or []) or '<empty>'}")
    print(f"可用路由: {', '.join(routes) if routes else '<none>'}")

    channels = list(getattr(config, "llm_channels", []) or [])
    print()
    print("渠道配置:")
    if channels:
        for index, channel in enumerate(channels, start=1):
            _print_channel(channel, index)
    else:
        print("  <未使用 LLM_CHANNELS>")

    deployments = list(getattr(config, "llm_model_list", []) or [])
    print()
    print("解析出的部署:")
    if deployments:
        for index, entry in enumerate(deployments, start=1):
            _print_deployment(entry, index)
    else:
        print("  <empty>")

    print()
    print("已配置模型:")
    configured = list(_configured_models(config))
    if configured:
        for field, model in configured:
            print(f"  {field}={model}")
    else:
        print("  <empty；系统会尝试从渠道或 API Key 自动推断>")

    print()
    print("模型匹配:")
    mismatches: List[tuple[str, str]] = []
    if not routes:
        print("  当前是 legacy/direct 模式，LITELLM_MODEL 直接交给 LiteLLM，不做渠道路由匹配。")
    elif not configured:
        print("  未显式配置主模型；系统会使用第一个可用路由。")
    else:
        for field, model in configured:
            matched = model in set(routes)
            if matched:
                print(f"  ✅ {field}={model}")
                continue
            mismatches.append((field, model))
            suggestions = _suggest_routes(model, routes)
            suggestion_text = ", ".join(suggestions) if suggestions else "<none>"
            print(f"  ❌ {field}={model} -> 不在当前路由中；候选: {suggestion_text}")

    print()
    print("配置校验:")
    if issues:
        for issue in issues:
            _print_issue(issue)
    else:
        print("  <no issues>")

    blocking = [
        issue for issue in issues
        if str(getattr(issue, "severity", "")) == "error"
        and str(getattr(issue, "field", "")) == "LITELLM_MODEL"
    ]
    if blocking or mismatches:
        print()
        print("提示：如果上面的模型名在 GitHub Actions 日志中显示为 ***，说明该值来自 Secrets；")
        print("      请把 LLM_<CHANNEL>_MODELS、LITELLM_MODEL、AGENT_LITELLM_MODEL 等非敏感模型名")
        print("      改放到 Variables，API Key 继续留在 Secrets。")

    print()
    if blocking:
        sys.stdout.flush()
        print("❌ 主模型与当前 LLM 渠道或高级模型路由配置不匹配，已停止分析。", file=sys.stderr)
        print(
            "请修正 LITELLM_MODEL，或删除它让系统自动选择渠道中的第一个模型。",
            file=sys.stderr,
        )
        return 1

    print("✅ LLM 模型路由预检通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
