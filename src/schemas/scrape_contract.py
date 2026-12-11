from datetime import date, datetime
from enum import Enum
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field, HttpUrl


# ==========================================
# 1. 枚举与基础约定
# ==========================================

class ExecutionMode(str, Enum):
    STATIC_HTTP = "static_http"          # 服务端直接静态抓取
    PLAYWRIGHT_RENDER = "playwright"     # 需 Worker 开浏览器渲染静态/动态 DOM
    PLAYWRIGHT_FLOW = "playwright_flow"  # 需 Worker 执行多步交互脚本（如选日期查价）


class JobStatus(str, Enum):
    PENDING = "pending"      # 待 Worker 领取
    RUNNING = "running"      # Worker 已 claim，执行中
    COMPLETED = "completed"  # Worker 已 complete，待/已完成落库
    FAILED = "failed"        # 执行失败（含重试计数）


class DomainTarget(str, Enum):
    NONE = "none"                          # 仅存 scraped_items，不写业务领域表
    VAN_MODELS = "van_models"              # 双写 scraped_items + van_models
    PRICING_INVENTORY = "pricing_inventory" # 双写 scraped_items + pricing_inventory


# ==========================================
# 2. 契约一：规则与任务下发契约 (Input Spec)
# ==========================================

class FieldExtractRule(BaseModel):
    """单字段提取规则"""
    selector: str = Field(..., description="CSS 选择器或相对路径，如 '.product_pod h3 a'")
    attr: str | None = Field(None, description="提取属性名（如 'href'、'src'）；为 None 时提取文本")
    regex: str | None = Field(None, description="可选正则提取，提取第一个捕获组")
    transform: Literal["strip", "float", "int", "bool_in_stock", "url_join"] | None = Field(
        None, description="内置轻量清洗算子"
    )
    required: bool = Field(False, description="必填校验，缺失时标记单条告警")


class ScrapeTaskSpec(BaseModel):
    """
    核心采集规则契约：
    - 同步 /api/v1/scrape/dry-run 直接接收此结构
    - 异步 jobs 表创建任务时存储此结构，Worker 调用 claimJob 时原样下发
    """
    workspace_id: str = Field(..., description="多租户工作空间 ID")
    task_id: str | None = Field(None, description="关联的任务模板 ID（dry-run 可为空）")
    target_url: str = Field(..., description="目标页面 URL")
    mode: ExecutionMode = Field(ExecutionMode.STATIC_HTTP, description="执行引擎模式")
    container_selector: str = Field(..., description="列表项外层容器选择器，如 '.product_pod'")
    fields: dict[str, FieldExtractRule] = Field(
        ...,
        description="字段名到提取规则的映射，如 {'title': ..., 'price': ..., 'url': ...}"
    )
    flow_script_name: str | None = Field(
        None, description="当 mode=playwright_flow 时指定预设交互流程标识，如 'camper_book_calendar'"
    )
    flow_params: dict[str, Any] = Field(
        default_factory=dict, description="交互流程动态参数，如 {'checkin': '2026-12-20', 'days': 3}"
    )
    max_items: int = Field(50, ge=1, le=500, description="单次最大提取条数（dry-run 建议传 5）")


# ==========================================
# 3. 契约二：采集原始输出契约 (Worker / Engine -> Server)
# ==========================================

class ExtractedRawItem(BaseModel):
    """单条原始提取记录"""
    source_url: str = Field(..., description="实际抓取页面 URL")
    dedup_key: str = Field(..., description="幂等去重键（如 URL + 车型名 + 日期 的哈希或拼接键）")
    raw_fields: dict[str, Any] = Field(..., description="按 ScrapeTaskSpec.fields 提取出的键值对")
    extracted_at: datetime = Field(default_factory=datetime.utcnow)


class RawExtractionPayload(BaseModel):
    """
    统一抓取结果载荷：
    - dry-run 接口底层先产出此结构，再截取 preview_items 返回前端
    - Playwright Worker 调用 POST /api/v1/jobs/{job_id}/complete 时必须提交此结构
    """
    job_id: str | None = Field(None, description="异步任务 ID（dry-run 为 None）")
    task_id: str | None = Field(None)
    workspace_id: str
    total_matched: int = Field(..., description="容器选择器命中的总节点数")
    items: list[ExtractedRawItem] = Field(default_factory=list, description="提取出的结构化原始条目")
    warnings: list[str] = Field(default_factory=list, description="非阻断性警告（如某条缺失可选字段）")


# ==========================================
# 4. 契约三：领域映射与双写契约 (Server -> DB)
# ==========================================

class DomainMappingConfig(BaseModel):
    """原始字段 -> 领域表字段映射配置"""
    target_domain: DomainTarget = Field(DomainTarget.NONE)
    column_mapping: dict[str, str] = Field(
        default_factory=dict,
        description="源字段名 -> 目标领域表字段名，如 {'title': 'model_name', 'price': 'daily_rate'}"
    )
    static_defaults: dict[str, Any] = Field(
        default_factory=dict,
        description="固定默认值，如 {'currency': 'JPY', 'source_site': 'example_van'}"
    )


class DualWriteSummary(BaseModel):
    """落库与双写执行回执（存入 jobs.result_summary 或返回接口）"""
    raw_inserted: int = 0
    raw_updated: int = 0
    domain_target: DomainTarget = DomainTarget.NONE
    domain_upserted: int = 0
    failed_items: int = 0
    errors: list[str] = Field(default_factory=list)