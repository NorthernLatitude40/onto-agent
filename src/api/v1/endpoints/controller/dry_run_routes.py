"""Dry-run preview endpoints for testing scraping rules."""
from fastapi import APIRouter, Body, HTTPException
from typing import List, Dict, Any
import logging

from src.model.scraper_schema import DryRunRequest, DryRunResponse
from src.service.playwright_scraper import PlaywrightScraper
from src.service.dry_run_api import dry_run_api_step
from src.common.url_guard import validate_public_url
from src.service.scraper_service import ScraperService

router = APIRouter()
logger = logging.getLogger(__name__)


async def _dry_run_single_step(
    target_url: str,
    container_selector: str,
    field_mappings: List[Dict[str, Any]],
    timeout: int = 10,
    limit: int = 5,
) -> DryRunResponse:
    """
    Execute a dry-run for a single scraping step.

    Fetching uses Playwright (browser-rendered HTML). Parsing uses the SAME function
    as the real execution path (parse_html_items), so preview and run stay consistent.

    Args:
        target_url: URL to scrape
        container_selector: CSS selector identifying item containers
        field_mappings: List of field mappings, evaluated inside each container
        timeout: Request timeout in seconds
        limit: Max number of items returned in the preview

    Returns:
        DryRunResponse with preview results
    """
    from src.service.parsing_utils import parse_html_items

    try:
        async with PlaywrightScraper() as scraper:
            context = await scraper.browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                ignore_https_errors=True,
            )
            page = await context.new_page()

            try:
                try:
                    await page.goto(target_url, timeout=max(timeout * 1000, 30000), wait_until="domcontentloaded")

                    if container_selector:
                        try:
                            await page.wait_for_selector(container_selector, timeout=timeout * 1000)
                        except Exception as wait_error:
                            logger.warning(f"Container selector not found immediately: {wait_error}")
                except Exception as goto_error:
                    raise HTTPException(status_code=500, detail=f"Navigation failed: {str(goto_error)}")

                html_content = await page.content()

                if not container_selector:
                    # No container selector - just return the HTML
                    return DryRunResponse(
                        success=True,
                        total_matched=1,
                        preview_items=[{"html": html_content}],
                        error=None,
                    )

                try:
                    rule = {"css_selector": container_selector, "mappings": field_mappings}
                    items = parse_html_items(html_content, [rule])
                    total_matched = len(items)

                    if total_matched == 0:
                        logger.info(
                            f"Dry-run produced no items (container_selector='{container_selector}'). "
                            f"Container may not match, or no field selector matched inside it."
                        )

                    return DryRunResponse(
                        success=True,
                        total_matched=total_matched,
                        preview_items=items[:limit],
                        error=None,
                    )
                except Exception as selector_error:
                    logger.error(
                        f"Dry-run parse failed (container_selector='{container_selector}'): {selector_error}",
                        exc_info=True,
                    )
                    return DryRunResponse(
                        success=False,
                        total_matched=0,
                        preview_items=[],
                        error=f"Selector error: {str(selector_error)}",
                    )

            finally:
                await page.close()
                await context.close()

    except Exception as e:
        logger.error(f"Dry-run failed: {e}", exc_info=True)
        return DryRunResponse(
            success=False,
            total_matched=0,
            preview_items=[],
            error=str(e),
        )


@router.post(
    "/scrape/dry-run",
    response_model=DryRunResponse,
    summary="步驟級試抓預覽（Dry-Run）",
    description="測試單一步驟的解析規則，即時預覽抓取效果（不寫入資料庫）",
)
async def dry_run_scrape(
    request: DryRunRequest = Body(..., examples=list({
        "normal": {
            "target_url": "https://example.com/products",
            "container_selector": ".product-item",
            "field_mappings": [
                {"source_key": ".product-name", "target_field": "name", "type": "css_selector"},
                {"source_key": ".product-price", "target_field": "price", "type": "css_selector"}
            ],
            "timeout": 10,
            "limit": 5
        }
    }.values()))
) -> DryRunResponse:
    """
    Execute a dry-run preview for a single scraping step.
    
    This endpoint allows testing parsing rules without writing to database.
    
    Args:
        request: DryRunRequest containing target URL, selector, and field mappings
        
    Returns:
        DryRunResponse with success status, matched count, preview items, and error message
    """

    if request.mode == "api":
        return await dry_run_api_step(request)

    try:
        validate_public_url(request.target_url)
    except ValueError as e:
        return DryRunResponse(success=False, total_matched=0, preview_items=[], error=str(e))

    try:
        result = await _dry_run_single_step(
            target_url=request.target_url,
            container_selector=request.container_selector,
            field_mappings=request.field_mappings,
            limit=request.limit,  # Pass the limit parameter for preview size control
            timeout=request.timeout,
        )
        return result
    except Exception as e:
        logger.error(f"Dry-run endpoint error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/scrape/dry-run/pipeline",
    response_model=DryRunResponse,
    summary="完整流程試抓預覽（Dry-Run）",
    description="測試完整爬蟲流程，包括解析、清理、驗證和去重，但不寫入資料庫。返回流程統計資訊。",
)
async def dry_run_pipeline(
    request: DryRunRequest = Body(..., examples=list({
        "normal": {
            "target_url": "https://example.com/products",
            "container_selector": ".product-item",
            "field_mappings": [
                {"source_key": ".product-name", "target_field": "name", "type": "css_selector"},
                {"source_key": ".product-price", "target_field": "price", "type": "css_selector"}
            ],
            "timeout": 10,
            "limit": 5
        }
    }.values()))
) -> DryRunResponse:
    """
    Execute a dry-run preview for the complete scraping pipeline.
    
    This endpoint tests the full scraping workflow including parsing, cleaning,
    validation, and deduplication without writing to the database. Returns
    pipeline statistics including valid_count, rejected_count, and duplicate_count.
    
    Args:
        request: DryRunRequest containing target URL, selector, and field mappings
        
    Returns:
        DryRunResponse with success status, matched count, preview items, error message,
        and pipeline statistics
    """
    if request.mode == "api":
        return await dry_run_api_step(request)
    
    try:
        validate_public_url(request.target_url)
    except ValueError as e:
        return DryRunResponse(success=False, total_matched=0, preview_items=[], error=str(e))
    
    try:
        scraper_service = ScraperService()
        result = await scraper_service.execute_scrape(
            config_id=None,
            run_id=None,
            is_dry_run=True,
            dry_run_config={
                "target_url": request.target_url,
                "container_selector": request.container_selector,
                "field_mappings": request.field_mappings,
                "timeout": request.timeout,
                "limit": request.limit
            }
        )
        
        return DryRunResponse(
            success=True,
            total_matched=result.get("pipeline_stats", {}).get("valid_count", 0),
            preview_items=result.get("preview_items", []),
            error=None,
            pipeline_stats=result.get("pipeline_stats", {})
        )
    except Exception as e:
        logger.error(f"Pipeline dry-run endpoint error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
