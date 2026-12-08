"""
ItemPulse 可视化元素选择器后端接口
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Dict, List, Optional, Any
import uuid
import logging

logger = logging.getLogger(__name__)

# 全局会话状态存储（内存）
picker_sessions: Dict[str, dict] = {}

router = APIRouter(prefix="/picker", tags=["ItemPulse 可视化选择器"])


class CreateSessionRequest(BaseModel):
    """创建选择会话请求"""
    target_url: str
    field_keys: List[str] = ["title", "price", "detail_link"]


class SessionResponse(BaseModel):
    """会话响应"""
    session_id: str
    launch_url: str
    field_keys: List[str]


class SubmitSelectorRequest(BaseModel):
    """提交选择器请求（油猴脚本回传）"""
    session_id: str
    page_url: str
    field_key: str
    css_selector: str
    attr: Optional[str] = None
    sample_texts: List[str]
    match_count: int


class SubmitSelectorResponse(BaseModel):
    """提交选择器响应"""
    ok: bool
    status: str


class SessionDetailResponse(BaseModel):
    """会话详情响应"""
    session_id: str
    target_url: str
    field_keys: List[str]
    status: str
    selectors: Dict[str, dict]


class DryRunPayloadRequest(BaseModel):
    """转换为Dry-Run负载的请求参数"""
    allow_partial: bool = False


class DryRunPayloadResponse(BaseModel):
    """转换后的Dry-Run负载响应"""
    target_url: str
    container_selector: Optional[str] = None
    field_mappings: List[Dict[str, Any]]
    timeout: int = 10
    limit: int = 5


@router.post("/sessions", response_model=SessionResponse)
def create_picker_session(request: CreateSessionRequest):
    """
    创建新的选择会话
    
    示例:
        POST /api/v1/picker/sessions
        {"target_url": "https://example.com/products", "field_keys": ["title", "price"]}
        
        返回:
        {"session_id": "abc123", "launch_url": "https://example.com/products?__itempulse_pick=abc123", "field_keys": ["title", "price"]}
    """
    session_id = str(uuid.uuid4())
    
    # 初始化会话状态
    picker_sessions[session_id] = {
        "target_url": request.target_url,
        "field_keys": request.field_keys,
        "status": "waiting",  # waiting -> picking -> completed
        "selectors": {},  # {field_key: {"selector": str, "attr": Optional[str], ...}}
    }
    
    # 构建启动 URL（附加查询参数用于油猴脚本识别）
    launch_url = f"{request.target_url}?__itempulse_pick={session_id}"
    
    return SessionResponse(
        session_id=session_id,
        launch_url=launch_url,
        field_keys=request.field_keys
    )


@router.post("/submit", response_model=SubmitSelectorResponse)
def submit_selector(request: SubmitSelectorRequest):
    """
    接收油猴脚本提交的选择器信息
    
    示例:
        POST /api/v1/picker/submit
        {"session_id": "abc123", "page_url": "https://example.com/products", 
         "field_key": "title", "css_selector": ".product-title", "attr": null, 
         "sample_texts": ["Product 1", "Product 2"], "match_count": 5}
    """
    session = picker_sessions.get(request.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # 更新选择器信息
    session["selectors"][request.field_key] = {
        "selector": request.css_selector,
        "attr": request.attr,
        "sample_texts": request.sample_texts,
        "match_count": request.match_count,
    }
    
    # 更新状态
    if session["status"] == "waiting":
        session["status"] = "picking"
    
    # 检查是否所有字段都已选择
    completed_fields = len(session["selectors"])
    total_fields = len(session["field_keys"])
    if completed_fields >= total_fields:
        session["status"] = "completed"
    
    return SubmitSelectorResponse(ok=True, status=session["status"])


@router.get("/sessions/{session_id}", response_model=SessionDetailResponse)
def get_session_detail(session_id: str):
    """
    获取会话详情（用于前端轮询）
    
    示例:
        GET /api/v1/picker/sessions/abc123
        
        返回:
        {"session_id": "abc123", "target_url": "https://example.com/products", 
         "field_keys": ["title", "price"], "status": "picking", 
         "selectors": {"title": {"selector": ".product-title", ...}}}
    """
    session = picker_sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return SessionDetailResponse(
        session_id=session_id,
        target_url=session["target_url"],
        field_keys=session["field_keys"],
        status=session["status"],
        selectors=session["selectors"]
    )


@router.post("/sessions/{session_id}/to-dry-run-payload", response_model=DryRunPayloadResponse)
def convert_session_to_dry_run_payload(session_id: str, request: DryRunPayloadRequest = DryRunPayloadRequest()):
    """
    将选择器会话转换为Dry-Run负载
    
    该端点将picker session中的选择器信息转换为与/dry-run API兼容的格式。
    支持自动推断容器选择器，并将字段映射到目标模型（title、price、availability、url/detail_link等）。
    
    当allow_partial为True时，允许在会话未完成时生成基于已选字段的预览负载。
    
    示例:
        POST /api/v1/picker/sessions/abc123/to-dry-run-payload
        {"allow_partial": true}
        
        返回:
        {
            "target_url": "https://example.com/products",
            "container_selector": ".product-item",
            "field_mappings": [
                {"source_key": ".product-title", "target_field": "title", "type": "css_selector"},
                {"source_key": ".product-price", "target_field": "price", "type": "css_selector"}
            ],
            "timeout": 10,
            "limit": 5
        }
    """
    session = picker_sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # 检查会话状态
    if request.allow_partial:
        # 允许部分字段：至少需要一个已选字段
        if len(session["selectors"]) == 0:
            raise HTTPException(
                status_code=400,
                detail="No selectors picked yet"
            )
    else:
        # 默认行为：要求会话完成
        if session["status"] != "completed":
            raise HTTPException(
                status_code=400,
                detail=f"Session not completed yet (current status: {session['status']})"
            )
    
    selectors = session["selectors"]
    target_url = session["target_url"]
    
    # 字段映射：将picker field_keys映射到目标模型
    field_mapping_config = {
        "title": "title",
        "price": "price",
        "availability": "availability",
        "url": "detail_link",
        "detail_link": "detail_link"
    }
    
    # 收集所有选择器
    field_mappings = []
    container_selectors = set()
    
    for field_key, selector_info in selectors.items():
        css_selector = selector_info.get("selector", "")
        attr = selector_info.get("attr")
        
        # 提取容器选择器（如果选择器包含整页路径，如article.product_pod > ...）
        if ">" in css_selector:
            parts = css_selector.split(">", 1)
            container_selector = parts[0].strip()
            field_selector = parts[1].strip()
            container_selectors.add(container_selector)
            
            # 使用相对选择器
            source_key = field_selector
        else:
            # 直接使用选择器
            source_key = css_selector
        
        # 确定目标字段
        target_field = field_mapping_config.get(field_key, field_key)
        
        # 构建映射
        mapping = {
            "source_key": source_key,
            "target_field": target_field,
            "type": "css_selector"
        }
        
        # 如果有属性选择器，添加attr字段
        if attr:
            mapping["attr"] = attr
        
        field_mappings.append(mapping)
    
    # 自动推断容器选择器（如果所有选择器都使用相同的容器）
    container_selector = None
    if len(container_selectors) == 1:
        container_selector = list(container_selectors)[0]
    elif len(container_selectors) > 1:
        # 如果有多个不同的容器，选择第一个作为默认值
        container_selector = list(container_selectors)[0]
        logger.warning(
            f"Session {session_id} has multiple container selectors: {container_selectors}. "
            f"Using first one: {container_selector}"
        )
    
    return DryRunPayloadResponse(
        target_url=target_url,
        container_selector=container_selector,
        field_mappings=field_mappings,
        timeout=10,
        limit=5
    )
