"""
Pydantic schemas for scraper API endpoints
"""
from typing import Optional, List, Literal, Union, Dict, Any
from pydantic import BaseModel, Field, ConfigDict, model_validator
from datetime import datetime

# Step mode types
StepMode = Literal["api", "browser", "html", "playwright","default"]
ParserType = Literal["jsonpath", "css_selector", "xpath", "regex"]

class Mapping(BaseModel):
    """Mapping between source and target fields"""
    source_key: str = Field(..., description="Source key/path to extract from")
    target_field: str = Field(..., description="Target field name in result")
    type: Optional[str] = Field(None, description="Selector type: 'css_selector', 'css', 'xpath'")
    model_id: Optional[str] = Field(None, description="Target database model ID (for multi-model scenarios)")
    attr: Optional[str] = Field(None, description="Attribute selector for CSS/XPath (Playwright mode)")

class ParsingRule(BaseModel):
    """Data parsing rule with multiple parser support"""
    id: Optional[str] = None
    name: str = Field(..., max_length=100, description="Rule display name")
    target_model: Optional[str] = Field(None, max_length=100, description="Model display name")
    jsonpath: Optional[str] = Field(None, description="JSONPath expression (optional)")
    css_selector: Optional[str] = Field(None, description="CSS selector (optional)")
    xpath: Optional[str] = Field(None, description="XPath expression (optional)")
    regex: Optional[str] = Field(None, description="Regex pattern (optional)")
    output_field: Optional[str] = Field(None, max_length=100, description="Target field name in result")
    mappings: List[Mapping] = Field(default_factory=list, description="Array of field mappings from source to target")
    required: bool = Field(default=False, description="Whether this rule is mandatory")
    
    model_config = ConfigDict()

class PlaywrightActionConfig(BaseModel):
    type: Literal["api", "playwright"]
    url: Optional[str] = None
    wait_selector: Optional[str] = None
    script: Optional[str] = ""
    playwright_headers: Optional[str] = ""

class ScraperStep(BaseModel):
  """Individual step in a scraper workflow with independent mode"""

  # 把它改成 Optional，預設值為 None，前端沒傳也不會報錯
  id: Optional[str] = Field(
      None, max_length=50, description="Unique step identifier"
  )
  name: str = Field(..., max_length=100, description="Step display name")
  mode: StepMode = Field(
      default="api", description="Step execution mode: 'api' or 'browser'"
  )
  target_url: str = Field(..., max_length=500, description="Target URL for this step")
  method: Literal["GET", "POST", "PUT", "DELETE"] = Field(
      default="GET", description="HTTP method"
  )
  params: Optional[Dict[str, Any]] = Field(
      None, description="Request parameters as JSON object"
  )
  headers: Optional[Dict[str, Any]] = Field(
      None, description="Headers as JSON object"
  )
  parsing_rules: Optional[Union[ParsingRule, List[ParsingRule]]] = Field(
      default=None,
      description="Single parsing rule or array of parsing rules for this step to extract target fields",
  )
  delay: Optional[int] = Field(
      None,
      ge=0,
      le=60000,
      description="Delay in milliseconds before executing this step (0-60000)",
  )
  retry_count: Optional[int] = Field(
      None,
      ge=1,
      le=10,
      description="Number of retries if step fails (1-10)",
  )
  target_model: Optional[str] = Field(
      None, max_length=50, description="Target database model ID for this step"
  )
  action_config: Optional[PlaywrightActionConfig] = None
  
  model_config = ConfigDict()

class ScrapeConfig(BaseModel):
    """Configuration for vehicle scraping task"""
    config_id: Optional[int] = None  # For selecting from dropdown
    target_url: Optional[str] = None  # Direct URL override (legacy format)
    headers: Optional[dict] = None
    timeout: Optional[int] = 10

class ScraperConfigResponse(BaseModel):
    """Response model for listing scraper configurations"""
    id: int
    name: str
    target_url: str
    is_active: bool
    mode: str  # Legacy global mode field
    created_at: Optional[str] = None
    
    model_config = ConfigDict(
        from_attributes=True,
        extra="ignore",
        json_schema_extra={
            "example": {
                "id": 1,
                "name": "GetLost NZ Campervan Scraper",
                "target_url": "https://getlostinnz.co.nz/",
                "is_active": True,
                "mode": "api",
                "created_at": "2024-01-15T10:30:00.000Z"
            }
        }
    )
    
class PipelineStats(BaseModel):
    """Pipeline statistics for scraping operations"""
    valid_count: int = Field(default=0, description="Number of valid items after cleaning and validation")
    rejected_count: int = Field(default=0, description="Number of items rejected during cleaning/validation")
    duplicate_count: int = Field(default=0, description="Number of duplicates found during deduplication")

class ScraperRunStats(BaseModel):
    status: Literal["idle", "running"] = "idle"
    last_run_at: Optional[datetime] = None
    success_rate: Optional[float] = None   # 0~1，前端自行轉成百分比
    total_items: int = 0

class ScraperConfigDetailResponse(BaseModel):
    """Detailed response for a specific scraper configuration"""
    id: int
    name: str
    target_url: str  # Legacy format
    headers: Optional[dict] = None
    timeout: int
    is_active: bool
    mode: str  # Legacy global mode field
    steps: Optional[List[ScraperStep]] = Field(None, description="Array of step configurations (new format)")
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    stats: ScraperRunStats = ScraperRunStats()
    
    model_config = ConfigDict(
        from_attributes=True,
        extra="ignore"
    )

class ScraperConfigCreate(BaseModel):
    """Request model for creating a new scraper configuration"""
    project_id: int = Field(..., description="ID of the project this config belongs to")
    name: str = Field(..., max_length=100, description="Configuration display name")
    target_url: Optional[str] = Field(None, max_length=500, description="Target URL to scrape (legacy format)")
    headers: Optional[dict] = Field(None, description="HTTP headers as key-value pairs")
    timeout: int = Field(default=10, ge=5, le=60, description="Request timeout in seconds (5-60)")
    mode: str = Field(default="api", pattern="^(html|api|playwright)$", description="Scraping mode: 'html', 'api', or 'playwright' (legacy global mode)")
    steps: Optional[List[ScraperStep]] = Field(None, description="Array of step configurations with individual modes (new format)")
    
    @model_validator(mode='before')
    @classmethod
    def validate_and_convert_steps(cls, values):
        """
        Validate and convert legacy step data format to new format.
        Handles field name mapping between frontend and backend models.
        """
        if 'steps' in values:
            converted_steps = []
            for step_data in values['steps']:
                # Use the adapter function from scraper_step_models
                from src.model.scraper_step_models import create_step_from_legacy_data
                converted_step = create_step_from_legacy_data(step_data)
                converted_steps.append(converted_step)
            
            # Replace legacy steps with converted steps
            values['steps'] = converted_steps
        
        return values

class ScraperConfigUpdate(BaseModel):
    """Request model for updating a scraper configuration"""
    group_id: int = Field(..., description="ID of the project this config belongs to")
    name: Optional[str] = Field(None, max_length=100, description="Configuration display name")
    target_url: Optional[str] = Field(None, max_length=500, description="Target URL to scrape (legacy format)")
    headers: Optional[dict] = Field(None, description="HTTP headers as key-value pairs")
    timeout: Optional[int] = Field(None, ge=5, le=60, description="Request timeout in seconds (5-60)")
    is_active: Optional[bool] = Field(None, description="Whether this config is active")
    mode: Optional[str] = Field(None, pattern="^(html|api|playwright)$", description="Scraping mode: 'html', 'api', or 'playwright' (legacy global mode)")
    steps: Optional[List[ScraperStep]] = Field(None, description="Array of step configurations with individual modes (new format)")

class ExecuteScrapeRequest(BaseModel):
    """Request model for executing a scrape with selected configuration"""
    config_id: int = Field(..., description="ID of the scraper configuration to execute")
    mode: Optional[str] = Field(None, description="Override scraping mode (html/api/playwright) - legacy global override")
    parsing_rules: Optional[List[ParsingRule]] = Field(None, description="Custom parsing rules to override step-level rules")

class DryRunRequest(BaseModel):
    """Request model for dry-run preview of a single scraping step"""
    target_url: str = Field(..., max_length=500, description="Target URL to scrape")
    container_selector: Optional[str] = Field(None, description="CSS selector or XPath to identify data containers")
    field_mappings: List[Mapping] = Field(default_factory=list, description="List of field mappings from source to target")
    proxy: Optional[str] = Field(None, max_length=200, description="Proxy URL for the request")
    timeout: Optional[int] = Field(default=10, ge=5, le=60, description="Request timeout in seconds (5-60)")
    limit: Optional[int] = Field(default=5, ge=1, le=20, description="Maximum number of items to preview (1-20)")
    mode: str = "html"
    method: Literal["GET", "POST"] = "GET"
    headers: Optional[Dict[str, str]] = None
    params: Optional[Dict[str, Any]] = None
    body: Optional[Any] = None

class ExecuteScrapeResponse(BaseModel):
    success: bool = True
    message: str = ""
    stats: Dict[str, Any] = Field(default_factory=dict)
    items_preview: List[Dict[str, Any]] = Field(default_factory=list)

class DryRunResponse(BaseModel):
    """Response model for dry-run preview results"""
    success: bool = Field(..., description="Whether the dry-run was successful")
    total_matched: int = Field(default=0, description="Total number of containers matched by selector")
    preview_items: List[Dict[str, Any]] = Field(default_factory=list, description="Preview of parsed items (up to limit)")
    error: Optional[str] = Field(None, description="Error message if dry-run failed")
    pipeline_stats: Optional[PipelineStats] = Field(None, description="Pipeline statistics for full pipeline dry-runs")
    
    @model_validator(mode='before')
    @classmethod
    def validate_and_convert_steps(cls, values):
        """
        Validate and convert legacy step data format to new format.
        Handles field name mapping between frontend and backend models.
        """
        if 'steps' in values:
            converted_steps = []
            for step_data in values['steps']:
                # Use the adapter function from scraper_step_models
                from src.model.scraper_step_models import create_step_from_legacy_data
                converted_step = create_step_from_legacy_data(step_data)
                converted_steps.append(converted_step)
            
            # Replace legacy steps with converted steps
            values['steps'] = converted_steps
        
        return values
