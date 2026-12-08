"""
Utility functions for parsing HTML content using various selector types.
"""
from typing import Any, Dict, List, Optional
import logging
import re
from lxml import etree

logger = logging.getLogger(__name__)


def safe_get_value(obj: Any, key: str, default: Any = None) -> Any:
    """
    Safely get a value from either a dict or a Pydantic model object.
    
    Args:
        obj: Either a dict or a Pydantic BaseModel instance
        key: The key/attribute name to retrieve
        default: Default value to return if key is not found
        
    Returns:
        The value associated with the key, or default if not found
    """
    try:
        # Try dict-style access first (for plain dictionaries)
        if isinstance(obj, dict):
            return obj.get(key, default)
        else:
            # For Pydantic models and other objects, use getattr with fallback to model_dump
            try:
                value = getattr(obj, key, None)
                if value is not None:
                    return value
                # If attribute exists but is None, still return it (don't fall back to default)
                return value
            except AttributeError:
                pass
            
            # Try model_dump for Pydantic models
            try:
                dumped = obj.model_dump()
                if isinstance(dumped, dict):
                    return dumped.get(key, default)
            except (AttributeError, Exception):
                pass
            
            return default
    except Exception as e:
        logger.warning(f"Failed to get value for key '{key}' from object: {e}")
        return default


def apply_css_selector_rule(html_content: str, selector: str, attr: Optional[str] = None) -> Any:
    """
    Apply CSS selector rule to extract data from HTML content.
    
    Args:
        html_content: HTML string to parse
        selector: CSS selector expression
        attr: Optional attribute name to extract (e.g., 'href', 'title').
              Special value "text" extracts the element's text content.
        
    Returns:
        Extracted value(s) or None if not found
    """
    try:
        tree = etree.HTML(html_content)
        elements = tree.cssselect(selector)
        
        if not elements:
            return None
        
        # Return list of values for multiple matches, single value for one match
        results = []
        for elem in elements:
            if attr == "text":
                # Get text content (special handling for "text" attribute)
                # Use itertext() which works with lxml.etree._Element
                import html as stdlib_html
                text = "".join(elem.itertext()).strip()
                if text:
                    results.append(stdlib_html.unescape(text))
            elif attr is not None:
                # Get attribute value
                value = elem.get(attr)
                if value is not None:
                    results.append(value.strip() if isinstance(value, str) else value)
            else:
                # Get text content (default behavior when no attr specified)
                # Use itertext() which works with lxml.etree._Element
                import html as stdlib_html
                text = "".join(elem.itertext()).strip()
                if text:
                    results.append(stdlib_html.unescape(text))
        
        return results[0] if len(results) == 1 else results
    except Exception as e:
        logger.error(f"CSS selector failed (selector='{selector}', attr={attr}): {e}")
        return None


def apply_xpath_rule(html_content: str, xpath_expr: str) -> Any:
    """
    Apply XPath rule to extract data from HTML content.
    
    Args:
        html_content: HTML string to parse
        xpath_expr: XPath expression
        
    Returns:
        Extracted value(s) or None if not found
    """
    try:
        tree = etree.HTML(html_content)
        elements = tree.xpath(xpath_expr)
        
        if not elements:
            return None
        
        # Return list of values for multiple matches, single value for one match
        results = []
        for elem in elements:
            if isinstance(elem, str):
                text = elem.strip()
                if text:
                    results.append(text)
            else:
                # Element node - get text content
                # Use itertext() which works with lxml.etree._Element
                import html as stdlib_html
                text = "".join(elem.itertext()).strip()
                if text:
                    results.append(stdlib_html.unescape(text))
        
        return results[0] if len(results) == 1 else results
    except Exception as e:
        logger.error(f"XPath failed (xpath='{xpath_expr}'): {e}")
        return None


def apply_regex_rule(text_content: str, pattern: str) -> Any:
    """
    Apply regex rule to extract data from text content.
    
    Args:
        text_content: Text string to search
        pattern: Regex pattern
        
    Returns:
        Extracted value(s) or None if not found
    """
    try:
        # Compile the regex pattern
        regex = re.compile(pattern)
        matches = regex.findall(text_content)
        
        if not matches:
            return None
        
        # Return list of values for multiple matches, single value for one match
        results = [m.strip() if isinstance(m, str) else m for m in matches if m]
        return results[0] if len(results) == 1 else results
    except re.error as e:
        logger.error(f"Invalid regex pattern '{pattern}': {e}")
        return None
    except Exception as e:
        logger.error(f"Regex extraction failed (pattern='{pattern}'): {e}")
        return None


def apply_parsing_rules(data: Any, rules: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Apply a list of parsing rules to data.
    
    Args:
        data: The data to parse (dict, list, or string)
        rules: List of parsing rule dictionaries
        
    Returns:
        Dictionary with parsed results for each field
    """
    result = {}
    if not rules:
        return result
    
    try:
        # Handle different data types
        if isinstance(data, (dict, list)):
            # JSON-like data - apply rules directly
            for rule in rules:
                field_name = safe_get_value(rule, "target_field", "")
                selector_type = safe_get_value(rule, "type", "css_selector")
                source_key = safe_get_value(rule, "selector", "") or safe_get_value(rule, "source_key", "")
                attr = safe_get_value(rule, "attr")
                
                if not field_name:
                    continue
                
                # Apply appropriate parsing based on selector type
                if selector_type in ["jsonpath", "JSONPath"]:
                    # JSONPath extraction (simplified - would need jsonpath-ng for full support)
                    try:
                        from jsonpath_ng import parse as jsonpath_parse
                        jsonpath_expr = jsonpath_parse(source_key)
                        matches = [match.value for match in jsonpath_expr.find(data)]
                        result[field_name] = matches[0] if len(matches) == 1 else matches if matches else None
                    except ImportError:
                        logger.warning("jsonpath-ng not available, skipping JSONPath rules")
                        result[field_name] = None
                elif selector_type in ["css_selector", "css"]:
                    # CSS selector on HTML content (data should be string)
                    if isinstance(data, str):
                        value = apply_css_selector_rule(data, source_key, attr)
                        result[field_name] = value
                    else:
                        result[field_name] = None
                elif selector_type == "xpath":
                    # XPath on HTML content (data should be string)
                    if isinstance(data, str):
                        value = apply_xpath_rule(data, source_key)
                        result[field_name] = value
                    else:
                        result[field_name] = None
                elif selector_type == "regex":
                    # Regex on text content (data should be string)
                    if isinstance(data, str):
                        value = apply_regex_rule(data, source_key)
                        result[field_name] = value
                    else:
                        result[field_name] = None
                else:
                    # Unknown selector type - skip or handle as direct lookup
                    result[field_name] = None
        elif isinstance(data, str):
            # HTML/text content - apply CSS selectors
            for rule in rules:
                field_name = safe_get_value(rule, "target_field", "")
                selector_type = safe_get_value(rule, "type", "css_selector")
                source_key = safe_get_value(rule, "selector", "") or safe_get_value(rule, "source_key", "")
                attr = safe_get_value(rule, "attr")
                
                if not field_name:
                    continue
                
                if selector_type in ["css_selector", "css"]:
                    value = apply_css_selector_rule(data, source_key, attr)
                    result[field_name] = value
                elif selector_type == "xpath":
                    value = apply_xpath_rule(data, source_key)
                    result[field_name] = value
                elif selector_type == "regex":
                    value = apply_regex_rule(data, source_key)
                    result[field_name] = value
        
    except Exception as e:
        logger.error(f"Error applying parsing rules: {e}")
    
    return result


def has_jsonpath_rules(rules: List[Dict[str, Any]]) -> bool:
    """
    Check if any rule is a JSONPath rule.
    
    Args:
        rules: List of parsing rule dictionaries
        
    Returns:
        True if any rule has type 'jsonpath' or 'JSONPath', False otherwise
    """
    for rule in rules:
        selector_type = safe_get_value(rule, "type", "")
        if selector_type in ["jsonpath", "JSONPath"]:
            return True
    return False


def is_jsonpath_rule(rule: Dict[str, Any]) -> bool:
    """
    Check if a single rule is a JSONPath rule.
    
    Args:
        rule: Parsing rule dictionary
        
    Returns:
        True if the rule has type 'jsonpath' or 'JSONPath', False otherwise
    """
    selector_type = safe_get_value(rule, "type", "")
    return selector_type in ["jsonpath", "JSONPath"]


def expand_parsed_result(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Expand a parsed result into multiple records if any field contains an array.
    
    Args:
        result: Dictionary with parsed results
        
    Returns:
        List of record dictionaries (possibly just the original result)
    """
    # Check if any value is a list with more than one element
    array_fields = {k: v for k, v in result.items() if isinstance(v, list) and len(v) > 1}
    
    if not array_fields:
        # No arrays to expand - return as single record
        return [result] if result else []
    
    # Multiple records needed - create one for each combination
    items = []
    
    # Get all unique values from array fields
    field_names = list(array_fields.keys())
    values_lists = list(array_fields.values())
    
    # Create records by combining values at the same index
    max_length = max(len(v) for v in values_lists)
    for i in range(max_length):
        item = {}
        for k, v_list in zip(field_names, values_lists):
            if i < len(v_list):
                item[k] = v_list[i]
            else:
                item[k] = None
        
        # Add non-array fields from original result
        for k, v in result.items():
            if not isinstance(v, list) or len(v) <= 1:
                item[k] = v
        
        items.append(item)
    
    return items