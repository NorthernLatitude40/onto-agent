"""API(JSON) 模式的試抓預覽：請求、占位符替換、JSONPath 解析，不寫庫。"""

from typing import Any, List

import httpx

from src.common.url_guard import validate_public_url
from src.model.scraper_schema import DryRunRequest, DryRunResponse
from src.service.parsing_utils import parse_json_items
from src.service.scraper_service import ScraperService

MAX_BYTES = 2 * 1024 * 1024

# 只借用 _simple_interpolate（日期占位符），不需要初始化整個 ScraperService
_interpolator = ScraperService.__new__(ScraperService)


def _interpolate(value: Any) -> Any:
    """遞歸替換字符串、字典、列表裡的 {{today+N|格式}} 占位符。"""
    if isinstance(value, str):
        return _interpolator._simple_interpolate(value, {})
    if isinstance(value, dict):
        return {k: _interpolate(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate(v) for v in value]
    return value


def _fail(error: str) -> DryRunResponse:
    return DryRunResponse(success=False, total_matched=0, preview_items=[], error=error)


def _field(m: Any, name: str) -> str:
    v = m.get(name) if isinstance(m, dict) else getattr(m, name, None)
    return v or ""


async def dry_run_api_step(request: DryRunRequest) -> DryRunResponse:
    url = _interpolate(request.target_url)
    headers = _interpolate(request.headers or {})
    params = _interpolate(request.params or {})
    body = _interpolate(request.body) if request.body is not None else None

    # 1. 安全校驗（必須在發請求之前）
    try:
        validate_public_url(url)
    except ValueError as e:
        return _fail(str(e))

    # 2. 發請求
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(request.timeout or 10),
            follow_redirects=False,
            proxy=request.proxy or None,
        ) as client:
            if request.method == "POST":
                resp = await client.post(url, headers=headers, params=params, json=body)
            else:
                resp = await client.get(url, headers=headers, params=params)
    except httpx.RequestError as e:
        return _fail(f"请求失败: {type(e).__name__}: {e}")

    if len(resp.content) > MAX_BYTES:
        return _fail("响应超过 2MB，已放弃解析")

    if not 200 <= resp.status_code < 300:
        snippet = resp.text[:200].replace("\n", " ")
        return _fail(f"请求失败: HTTP {resp.status_code}。响应内容: {snippet}")

    # 3. 必須是 JSON
    try:
        data = resp.json()
    except ValueError:
        return _fail("响应不是合法 JSON（请确认 URL 返回的是 JSON，而不是网页）")

    # 4. 映射 → parse_json_items 的規則格式：一條規則，所有映射放一起
    mappings = [
        {"target_field": _field(m, "target_field"), "source_key": _field(m, "source_key")}
        for m in request.field_mappings
    ]
    mappings = [m for m in mappings if m["target_field"] and m["source_key"]]
    if not mappings:
        return _fail("没有可用的字段映射（需要同时填写源字段和目标字段）")

    rule = {"jsonpath": request.container_selector or "", "mappings": mappings}
    items: List[dict] = parse_json_items(data, [rule])

    # 5. 沒匹配：指出是哪些路徑
    if not items:
        keys = ", ".join(m["source_key"] for m in mappings)
        return _fail(f"JSONPath 没有匹配到任何数据，请检查路径: {keys}")

    return DryRunResponse(
        success=True,
        total_matched=len(items),
        preview_items=items[: request.limit or 5],
        error=None,
    )