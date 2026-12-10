"""
Utility functions for parsing HTML content using various selector types.
"""
from typing import Any, Dict, List, Optional
import logging
import re
from lxml import etree
import lxml.html
from functools import lru_cache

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


def parse_html_with_rules(html_content: str, rules: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Parse HTML content using a list of parsing rules.
    
    This function applies CSS selectors, XPath expressions, and regex patterns
    to extract data from HTML content based on the provided rules.
    
    Args:
        html_content: The HTML content to parse
        rules: A list of parsing rules. Each rule should have a 'type' field
               indicating the type of rule (e.g., 'css_selector', 'xpath', 'regex')
               and other fields specific to that rule type.
    
    Returns:
        A dictionary containing the parsed results for each rule
    """
    result = {}
    
    if not rules:
        return result
    
    try:
        from lxml import etree, cssselect
        
        # Parse HTML content once
        tree = etree.HTML(html_content)
        
        for rule in rules:
            rule_type = rule.get('type')
            field_name = rule.get('field', 'value')
            
            if rule_type == 'css_selector':
                # Apply CSS selector rule
                selector = rule.get('selector')
                attr = rule.get('attr')
                value = apply_css_selector_rule(html_content, selector, attr)
                result[field_name] = value
                
            elif rule_type == 'xpath':
                # Apply XPath rule
                xpath_expr = rule.get('xpath')
                value = apply_xpath_rule(html_content, xpath_expr)
                result[field_name] = value
                
            elif rule_type == 'regex':
                # Apply regex rule
                pattern = rule.get('pattern')
                value = apply_regex_rule(html_content, pattern)
                result[field_name] = value
                
        return result
        
    except ImportError:
        # Fallback if lxml is not available
        for rule in rules:
            rule_type = rule.get('type')
            field_name = rule.get('field', 'value')
            
            if rule_type == 'regex':
                pattern = rule.get('pattern')
                value = apply_regex_rule(html_content, pattern)
                result[field_name] = value
        
        return result


# ---------------------------------------------------------------------------
# Container-based HTML parsing (css_selector = item container, mappings = fields)
# ---------------------------------------------------------------------------

def _html_to_tree(content: Any):
    """Parse HTML (str or bytes) as UTF-8 into an lxml.html tree."""
    data = content if isinstance(content, bytes) else str(content).encode("utf-8")
    parser = lxml.html.HTMLParser(encoding="utf-8")
    return lxml.html.document_fromstring(data, parser=parser)


def _norm_text(el: Any) -> str:
    return " ".join(el.text_content().split())


def _extract_mapping(container: Any, mapping: Any) -> Any:
    """Extract one field from inside a container element (relative selector)."""
    mtype = safe_get_value(mapping, "type", "css") or "css"
    key = safe_get_value(mapping, "source_key", "") or safe_get_value(mapping, "selector", "")
    attr = safe_get_value(mapping, "attr")
    if not key:
        return None
    if key.lstrip().startswith("$"):
        # JSONPath expression: not applicable to HTML, skip silently
        return None
    try:
        if mtype in ("css", "css_selector"):
            els = container.cssselect(key)
        elif mtype == "xpath":
            els = container.xpath(key)
        elif mtype == "regex":
            m = re.search(key, container.text_content())
            if not m:
                return None
            return (m.group(1) if m.groups() else m.group(0)).strip()
        else:
            logger.warning("Unsupported mapping type: %s", mtype)
            return None
    except Exception as e:
        logger.warning("Mapping failed (type=%s, key=%s): %s", mtype, key, e)
        return None

    if not els:
        return None
    el = els[0]
    if isinstance(el, str):  # xpath text() / @attr result
        return " ".join(el.split()) or None
    if attr in (None, "", "text"):
        return _norm_text(el) or None
    val = el.get(attr)
    return val.strip() if isinstance(val, str) else val


def parse_html_items(content: Any, rules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Parse HTML into a list of item dicts.

    - rule has `mappings`: css_selector/xpath selects item CONTAINERS; each mapping is
      evaluated inside each container -> one dict per container.
    - rule has no `mappings`: legacy behaviour, one {output_field or 'item': value} per match.

    dry-run and execute should both call this function so results stay identical.
    Requires the `cssselect` package (pip install cssselect).
    """
    items: List[Dict[str, Any]] = []
    if not rules:
        return items
    try:
        tree = _html_to_tree(content)
    except Exception as e:
        logger.error("HTML parse failed: %s", e)
        return items

    for rule in rules:
        mappings = safe_get_value(rule, "mappings") or []
        css = safe_get_value(rule, "css_selector")
        xp = safe_get_value(rule, "xpath")
        rx = safe_get_value(rule, "regex")
        out_field = safe_get_value(rule, "output_field") or "item"
        rule_attr = safe_get_value(rule, "attribute")

        try:
            if css:
                nodes = tree.cssselect(css)
            elif xp:
                nodes = tree.xpath(xp)
            else:
                nodes = [tree] if mappings else []
        except Exception as e:
            logger.error("Container selector failed (css=%s, xpath=%s): %s", css, xp, e)
            continue

        if mappings:
            for node in nodes:
                if isinstance(node, str):
                    continue
                item = {
                    safe_get_value(m, "target_field"): _extract_mapping(node, m)
                    for m in mappings
                    if safe_get_value(m, "target_field")
                }
                if any(v is not None for v in item.values()):
                    items.append(item)
            continue

        # ---- legacy: no mappings ----
        if rx and not (css or xp):
            for m in re.findall(rx, tree.text_content()):
                if m:
                    items.append({out_field: m.strip() if isinstance(m, str) else m})
            continue
        for node in nodes:
            if isinstance(node, str):
                val = " ".join(node.split())
            elif rule_attr and rule_attr != "text":
                val = node.get(rule_attr)
            else:
                val = _norm_text(node)
            if val:
                items.append({out_field: val})

    return items


# ---------------------------------------------------------------------------
# Container-based JSON parsing (rule.jsonpath = item container, mappings = relative paths)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=512)
def _compile_jsonpath(path: str):
    from jsonpath_ng.ext import parse as jsonpath_parse
    return jsonpath_parse(path)


def _json_find(node: Any, path: str) -> List[Any]:
    path = (path or "").strip()
    if not path:
        return []
    if not path.startswith("$"):
        path = "$." + path
    try:
        return [m.value for m in _compile_jsonpath(path).find(node)]
    except Exception as e:
        logger.warning("JSONPath failed (path=%s): %s", path, e)
        return []


def _json_containers(data: Any, container_path: Optional[str]):
    """
    Return (item_nodes, group_key).

    If container_path resolves to dicts (or lists of dicts) it is used as the item container.
    Otherwise (empty, or it points at a scalar like "$.product.name") fall back to the
    root: every dict in a top-level list, or the root dict itself.
    """
    if container_path:
        nodes: List[Dict[str, Any]] = []
        for v in _json_find(data, container_path):
            if isinstance(v, dict):
                nodes.append(v)
            elif isinstance(v, list):
                nodes.extend(x for x in v if isinstance(x, dict))
        if nodes:
            return nodes, container_path
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)], "$"
    if isinstance(data, dict):
        return [data], "$"
    return [], "$"


def _json_value(node: Any, path: str) -> Any:
    vals = _json_find(node, path)
    if not vals:
        return None
    return vals[0] if len(vals) == 1 else vals


def parse_json_items(data: Any, rules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Parse JSON into a list of item dicts, one per container node.

    - Container: rule["jsonpath"] if it resolves to objects, else every object in the
      top-level array (or the root object).
    - Each mapping's source_key is a JSONPath evaluated relative to that container.
    - Rules that share the same container are MERGED by position into one record, so
      several rules (e.g. one per target table) produce one dict per item.

    Requires `pip install jsonpath-ng`.
    """
    try:
        import jsonpath_ng.ext  # noqa: F401
    except ImportError:
        logger.error("jsonpath-ng is not installed (pip install jsonpath-ng); cannot parse JSON rules")
        return []

    groups: Dict[str, List[Dict[str, Any]]] = {}
    for rule in rules or []:
        mappings = safe_get_value(rule, "mappings") or []
        if not mappings:
            continue
        nodes, key = _json_containers(data, safe_get_value(rule, "jsonpath"))
        rows = groups.setdefault(key, [])
        for i, node in enumerate(nodes):
            fields: Dict[str, Any] = {}
            for m in mappings:
                target = safe_get_value(m, "target_field")
                source = safe_get_value(m, "source_key", "") or safe_get_value(m, "selector", "")
                if target and source:
                    fields[target] = _json_value(node, source)
            if i < len(rows):
                for k, v in fields.items():
                    if k not in rows[i] or v is not None:
                        rows[i][k] = v
            else:
                rows.append(fields)

    items: List[Dict[str, Any]] = []
    for rows in groups.values():
        items.extend(r for r in rows if any(v is not None for v in r.values()))
    return items