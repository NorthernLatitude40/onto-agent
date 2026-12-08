"""Dry-run preview endpoints for testing scraping rules."""
from fastapi import APIRouter, Body, HTTPException
from typing import List, Dict, Any
import logging

from src.model.scraper_schema import DryRunRequest, DryRunResponse
from src.service.playwright_scraper import PlaywrightScraper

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
    
    Args:
        target_url: URL to scrape
        container_selector: CSS selector or XPath to identify data containers
        field_mappings: List of field mappings from source to target
        timeout: Request timeout in seconds
        
    Returns:
        DryRunResponse with preview results
    """
    try:
        # Use Playwright scraper for dry-run
        async with PlaywrightScraper() as scraper:
            # Launch browser context
            context = await scraper.browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                ignore_https_errors=True,
            )
            page = await context.new_page()
            
            try:
                # Navigate to target URL with domcontentloaded wait and container selector check
                try:
                    await page.goto(target_url, timeout=max(timeout * 1000, 30000), wait_until="domcontentloaded")
                    
                    # Wait for container selector if provided (with timeout)
                    if container_selector:
                        try:
                            await page.wait_for_selector(container_selector, timeout=timeout * 1000)
                        except Exception as wait_error:
                            logger.warning(f"Container selector not found immediately: {wait_error}")
                except Exception as goto_error:
                    raise HTTPException(status_code=500, detail=f"Navigation failed: {str(goto_error)}")
                
                # Get HTML content
                html_content = await page.content()
                
                # Find containers using selector
                if container_selector:
                    try:
                        # Get HTML content and parse with lxml
                        html_content = await page.content()
                        from lxml import etree
                        tree = etree.HTML(html_content)
                        
                        # Try CSS selector first
                        containers = tree.cssselect(container_selector)
                        total_matched = len(containers)
                        
                        # Extract HTML from each container for parsing
                        preview_items = []
                        
                        for i, container in enumerate(containers[:limit]):
                            try:
                                # Get inner HTML of container (convert lxml element to string)
                                from lxml import etree, html
                                container_html = etree.tostring(container, encoding='unicode')
                                
                                # Apply field mappings to extract data
                                parsed_item = {}
                                for mapping in field_mappings:
                                    # Support both 'selector' and 'source_key' for backward compatibility
                                    from src.service.parsing_utils import safe_get_value
                                    source_key = safe_get_value(mapping, "selector", "") or safe_get_value(mapping, "source_key", "")
                                    target_field = safe_get_value(mapping, "target_field", "")
                                    selector_type = safe_get_value(mapping, "type", "css_selector")
                                    attr = safe_get_value(mapping, "attr")

                                    if not source_key or not target_field:
                                        logger.warning(
                                            f"Skipping field mapping in container {i} "
                                            f"- missing source_key or target_field "
                                            f"(source_key='{source_key}', target_field='{target_field}', type={selector_type})"
                                        )
                                        continue
                                    
                                    # Apply parsing based on selector type
                                    try:
                                        if selector_type in ["css_selector", "css"]:
                                            from src.service.parsing_utils import apply_css_selector_rule
                                            value = apply_css_selector_rule(container_html, source_key, attr)
                                            parsed_item[target_field] = value
                                        elif selector_type == "xpath":
                                            from src.service.parsing_utils import apply_xpath_rule
                                            value = apply_xpath_rule(container_html, source_key)
                                            parsed_item[target_field] = value
                                        elif selector_type == "regex":
                                            # For regex, we need text content first
                                            text_content = etree.tostring(container, encoding='unicode')
                                            from src.service.parsing_utils import apply_regex_rule
                                            value = apply_regex_rule(text_content, source_key)
                                            parsed_item[target_field] = value
                                        else:
                                            logger.warning(f"Unknown selector type: {selector_type}")
                                    except Exception as parse_error:
                                        logger.error(
                                            f"Failed to parse field '{target_field}' in container {i}: "
                                            f"source_key='{source_key}', selector_type='{selector_type}', attr={attr}, error={parse_error}"
                                        )
                                        continue
                                
                                # Enhanced observability: log when parsed_item is empty or contains only None values
                                # Check if any field has valid data (not None, not empty list, and not empty string)
                                has_valid_data = False
                                for value in parsed_item.values():
                                    if value is None:
                                        continue
                                    elif isinstance(value, list):
                                        # For list results from selectors, check if any element is non-empty
                                        if value and any(str(v).strip() != "" for v in value):
                                            has_valid_data = True
                                            break
                                    elif str(value).strip() != "":
                                        has_valid_data = True
                                        break
                                
                                if not has_valid_data:
                                    logger.info(
                                        f"Container {i} produced no valid extracted fields. "
                                        f"This may indicate that field selectors did not match within the container. "
                                        f"Total containers matched: {total_matched}, limit: {limit}"
                                    )
                                
                                if has_valid_data:
                                    preview_items.append(parsed_item)
                            except Exception as item_error:
                                logger.error(
                                    f"Failed to parse container {i} (total_matched={total_matched}): "
                                    f"container_html_length={len(container_html) if container_html else 0}, error={item_error}"
                                )
                                continue
                        
                        return DryRunResponse(
                            success=True,
                            total_matched=total_matched,
                            preview_items=preview_items,
                            error=None
                        )
                    except Exception as selector_error:
                        logger.error(
                            f"Container selector failed (container_selector='{container_selector}'): "
                            f"error={selector_error}, total_matched_before_error={total_matched if 'total_matched' in locals() else 0}"
                        )
                        return DryRunResponse(
                            success=False,
                            total_matched=0,
                            preview_items=[],
                            error=f"Selector error: {str(selector_error)}"
                        )
                else:
                    # No container selector - just return the HTML
                    return DryRunResponse(
                        success=True,
                        total_matched=1,
                        preview_items=[{"html": html_content}],
                        error=None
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
            error=str(e)
        )


@router.post(
    "/scrape/dry-run",
    response_model=DryRunResponse,
    summary="步驟級試抓預覽（Dry-Run）",
    description="測試單一步驟的解析規則，即時預覽抓取效果（不寫入資料庫）",
)
async def dry_run_scrape(
    request: DryRunRequest = Body(..., examples={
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
    })
) -> DryRunResponse:
    """
    Execute a dry-run preview for a single scraping step.
    
    This endpoint allows testing parsing rules without writing to database.
    
    Args:
        request: DryRunRequest containing target URL, selector, and field mappings
        
    Returns:
        DryRunResponse with success status, matched count, preview items, and error message
    """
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
