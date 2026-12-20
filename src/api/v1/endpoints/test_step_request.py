from fastapi import APIRouter, Request
from typing import Dict, Any
import re
from datetime import datetime, timedelta, timezone

router = APIRouter()

# Template interpolation function (same as in scraper_service.py)
_DATE_TEMPLATE = re.compile(r"\{\{\s*today\s*([+-]\s*\d+)?\s*(?:\|\s*([^}]*?))?\s*\}\}")

def _simple_interpolate(text: str, context: Dict[str, Any]) -> str:
    """
    Replace date templates in a string (evaluated at execution time, UTC date):

      {{today}}                       -> 2026-12-11
      {{today+14}}                    -> date 14 days from today (YYYY-MM-DD)
      {{today+14|%Y-%m-%dT11:00:00}}  -> custom strftime format

    Any other {{...}} template is left unchanged.
    """
    if not isinstance(text, str) or "{{" not in text:
        return text

    today = datetime.now(timezone.utc).date()

    def _replace(m):
        offset = int(m.group(1).replace(" ", "")) if m.group(1) else 0
        fmt = m.group(2) or "%Y-%m-%d"
        d = today + timedelta(days=offset)
        return datetime(d.year, d.month, d.day).strftime(fmt)

    return _DATE_TEMPLATE.sub(_replace, text)

def _interpolate(value: Any) -> Any:
    """Recursively replace string templates in dict/list/string values."""
    if isinstance(value, str):
        return _simple_interpolate(value, {})
    elif isinstance(value, dict):
        return {k: _interpolate(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_interpolate(v) for v in value]
    return value

# @router.post("/test-step-request")
# async def test_step_request(request: Request):
    """
    Test endpoint that simulates API responses from step 1 (first scraping step)
    for frontend manual JSON input feature.

    Accepts POST requests with URL, method, headers, params, and body.
    Returns mock JSON data that resembles real API responses.
    """

    # Get request data
    request_data = await request.json()

    # Validate required fields
    if not all(key in request_data for key in ["url", "method"]):
        return {
            "code": 400,
            "message": "Missing required fields: url and method are required",
            "data": None
        }

    # Prepare downstream HTTP request parameters
    # Filter out HTTP/2 pseudo-headers from headers
    headers = {k: v for k, v in request_data.get("headers", {}).items()
               if not (k.lower() in ["method", "authority", "path", "scheme"] or k.startswith(":"))}

    # Template interpolation - recursively render {{today+N|format}} templates
    # in url, headers, params, body/json/data before making downstream request
    interpolated_data = _interpolate(request_data)

    # Determine what to send as body/json/params based on method and content
    downstream_kwargs = {
        "url": interpolated_data["url"],
        "method": request_data["method"].upper(),  # Don't interpolate method
        "headers": headers,
        "timeout": 30.0
    }

    # Handle params field - this is where frontend sends the actual request data
    if "params" in interpolated_data and isinstance(interpolated_data["params"], dict):
        params = interpolated_data["params"]
        
        # For GET requests, send params as query string
        if downstream_kwargs["method"] == "GET":
            downstream_kwargs["params"] = params
        
        # For POST/PUT/PATCH, send params as JSON body only if no explicit body/data/json is provided
        elif downstream_kwargs["method"] in ["POST", "PUT", "PATCH"]:
            # Only use params as json body if no other body content is specified
            if "body" not in request_data and "data" not in request_data and "json" not in request_data:
                downstream_kwargs["json"] = params
    
    # Handle explicit body/json/data fields (already interpolated)
    if "body" in interpolated_data and isinstance(interpolated_data["body"], (dict, list)):
        downstream_kwargs["json"] = interpolated_data["body"]
    elif "data" in interpolated_data and isinstance(interpolated_data["data"], (dict, list)):
        downstream_kwargs["data"] = interpolated_data["data"]
    elif "json" in interpolated_data and isinstance(interpolated_data["json"], (dict, list)):
        downstream_kwargs["json"] = interpolated_data["json"]
    
    # Log the actual request being made (before making it)
    import logging
    logger = logging.getLogger(__name__)
    logger.info("Making downstream request with:")
    logger.info(f"  Method: {downstream_kwargs['method']}")
    logger.info(f"  URL: {downstream_kwargs['url']}")
    logger.info(f"  Headers: {downstream_kwargs.get('headers', {})}")
    logger.info(f"  JSON: {downstream_kwargs.get('json', 'Not provided')}")
    logger.info(f"  Params: {downstream_kwargs.get('params', 'Not provided')}")
    
    # Make the actual HTTP request
    import httpx
    try:
        async with httpx.AsyncClient() as client:
            print("DEBUG_DOWNSTREAM:", downstream_kwargs.get("method"), downstream_kwargs.get("url"), downstream_kwargs.get("json"), downstream_kwargs.get("params"), flush=True)
            response = await client.request(**downstream_kwargs)
            
            # Extract response data and headers
            try:
                response_data = response.json()
            except (ValueError, json.JSONDecodeError):
                # If response is not JSON, return as string
                response_data = response.text
            
            response_headers = dict(response.headers)
            
            return {
                "code": 200,
                "message": "Test step request completed successfully",
                "data": {
                    "response_data": response_data,
                    "status_code": response.status_code,
                    "headers": response_headers
                }
            }
    
    except httpx.TimeoutException:
        return {
            "code": 504,
            "message": "Target API request timeout",
            "data": None
        }
    except httpx.RequestError as e:
        error_msg = str(e)
        if "Connection refused" in error_msg or "Failed to connect" in error_msg:
            return {
                "code": 502,
                "message": f"Cannot connect to target API: {error_msg}",
                "data": None
            }
        elif "timeout" in error_msg.lower():
            return {
                "code": 504,
                "message": "Target API request timeout",
                "data": None
            }
        else:
            return {
                "code": 502,
                "message": f"Target API request error: {error_msg}",
                "data": None
            }