"""
Data Cleaning and Validation Module
===================================

Provides field-level cleaning and record-level validation for scraper pipelines.

Features:
1. Field-level cleaning: trim, whitespace normalization, value extraction, URL normalization,
   HTML entity decoding, and type conversion
2. Record-level validation: required fields, non-empty checks, format rules (regex/range),
   and failure strategies (drop_item, keep_with_warnings, fail_step)
3. Structured results: valid_items, rejected_items, warnings
"""
from typing import Dict, List, Any, Optional, Union, Tuple
import re
import html
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode
from decimal import Decimal, InvalidOperation
import json

# =============================================================================
# CONSTANTS AND TYPE DEFINITIONS
# =============================================================================

class CleaningStrategy:
    """Field-level cleaning strategies"""
    TRIM = "trim"
    COLLAPSE_WHITESPACE = "collapse_whitespace"
    EXTRACT_NUMBER = "extract_number"
    EXTRACT_PRICE = "extract_price"
    NORMALIZE_URL = "normalize_url"
    DECODE_HTML = "decode_html"
    TYPE_CONVERSION = "type_conversion"

class ValidationStrategy:
    """Record-level validation strategies"""
    DROP_ITEM = "drop_item"
    KEEP_WITH_WARNINGS = "keep_with_warnings"
    FAIL_STEP = "fail_step"

# Result types
CleaningResult = Dict[str, Any]
ValidationResult = Dict[str, Any]

# =============================================================================
# CLEANING RULE MODELS
# =============================================================================

class FieldCleaningRule:
    """
    Field-level cleaning rule that extends ParsingRule structure.
    
    This model follows the same pattern as existing ParsingRule types
    (JsonPathRule, CssSelectorRule, etc.) for consistency.
    """
    def __init__(
        self,
        field_name: str,
        strategy: str,
        params: Optional[Dict[str, Any]] = None,
        required: bool = False
    ):
        """
        Initialize a field cleaning rule.
        
        Args:
            field_name: Name of the field to clean
            strategy: Cleaning strategy (from CleaningStrategy)
            params: Strategy-specific parameters
            required: Whether this field is required after cleaning
        """
        self.field_name = field_name
        self.strategy = strategy
        self.params = params or {}
        self.required = required
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert rule to dictionary format"""
        return {
            "field_name": self.field_name,
            "strategy": self.strategy,
            "params": self.params,
            "required": self.required
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'FieldCleaningRule':
        """Create rule from dictionary"""
        return cls(
            field_name=data["field_name"],
            strategy=data["strategy"],
            params=data.get("params", {}),
            required=data.get("required", False)
        )

class MultiFieldCleaningRule:
    """
    Container for multiple field cleaning rules (similar to MultiParserRule concept).
    
    This allows applying multiple cleaning operations to the same or different fields.
    """
    def __init__(self, rules: List[FieldCleaningRule]):
        self.rules = rules
    
    def to_dict(self) -> Dict[str, Any]:
        return {"rules": [rule.to_dict() for rule in self.rules]}
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'MultiFieldCleaningRule':
        rules = [FieldCleaningRule.from_dict(rule_data) for rule_data in data["rules"]]
        return cls(rules)

# =============================================================================
# VALIDATION RULE MODELS
# =============================================================================

class ValidationRule:
    """
    Record-level validation rule.
    
    Validates entire records based on multiple criteria and applies
    failure strategies when validation fails.
    """
    def __init__(
        self,
        field_validations: Optional[List[Dict[str, Any]]] = None,
        format_rules: Optional[List[Dict[str, Any]]] = None,
        failure_strategy: str = ValidationStrategy.DROP_ITEM
    ):
        """
        Initialize validation rule.
        
        Args:
            field_validations: List of field-specific validations
                Each entry: {"field": str, "required": bool, "allow_empty": bool}
            format_rules: List of format-based validations
                Each entry: {
                    "field": str,
                    "type": "regex" | "number_range",
                    "pattern" | "min" | "max": Any,
                    "error_msg": Optional[str]
                }
            failure_strategy: What to do when validation fails
        """
        self.field_validations = field_validations or []
        self.format_rules = format_rules or []
        self.failure_strategy = failure_strategy
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "field_validations": self.field_validations,
            "format_rules": self.format_rules,
            "failure_strategy": self.failure_strategy
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ValidationRule':
        return cls(
            field_validations=data.get("field_validations", []),
            format_rules=data.get("format_rules", []),
            failure_strategy=data.get("failure_strategy", ValidationStrategy.DROP_ITEM)
        )

# =============================================================================
# CLEANING FUNCTIONS
# =============================================================================

def clean_field_value(
    value: Any,
    strategy: str,
    params: Optional[Dict[str, Any]] = None
) -> Tuple[Any, List[str]]:
    """
    Apply cleaning strategy to a field value.
    
    Args:
        value: The raw field value
        strategy: Cleaning strategy to apply
        params: Strategy-specific parameters
        
    Returns:
        Tuple of (cleaned_value, warnings)
    """
    warnings = []
    params = params or {}
    
    if value is None or value == "":
        return None, warnings
    
    try:
        if strategy == CleaningStrategy.TRIM:
            # Simple whitespace trimming
            cleaned = str(value).strip()
            return cleaned if cleaned else None, warnings
        
        elif strategy == CleaningStrategy.COLLAPSE_WHITESPACE:
            # Collapse multiple whitespaces to single space
            cleaned = re.sub(r'\s+', ' ', str(value)).strip()
            return cleaned if cleaned else None, warnings
        
        elif strategy == CleaningStrategy.EXTRACT_NUMBER:
            # Extract first number from string
            match = re.search(r'-?\d+(\.\d+)?', str(value))
            if match:
                try:
                    return float(match.group(0)), warnings
                except (ValueError, TypeError):
                    pass
            return None, warnings
        
        elif strategy == CleaningStrategy.EXTRACT_PRICE:
            # Extract price from various formats ($12.99, 12,99 €, etc.)
            # Handle commas as decimal separators and dots as thousand separators
            cleaned_str = str(value)
            
            # Replace comma with dot for decimal point (European format)
            if ',' in cleaned_str and '.' not in cleaned_str:
                cleaned_str = cleaned_str.replace(',', '.')
            elif ',' in cleaned_str and '.' in cleaned_str:
                # Remove thousand separators (commas after decimal or before digits)
                parts = cleaned_str.split('.')
                if len(parts) == 2:
                    integer_part = parts[0].replace(',', '')
                    decimal_part = parts[1]
                    cleaned_str = f"{integer_part}.{decimal_part}"
            
            match = re.search(r'-?\d+(\.\d+)?', cleaned_str)
            if match:
                try:
                    return float(match.group(0)), warnings
                except (ValueError, TypeError):
                    pass
            return None, warnings
        
        elif strategy == CleaningStrategy.NORMALIZE_URL:
            # Normalize URL: add scheme if missing, sort query params, etc.
            url_str = str(value).strip()
            
            if not url_str:
                return None, warnings
            
            # Add https:// if no scheme present
            if not url_str.startswith(('http://', 'https://')):
                url_str = 'https://' + url_str
            
            try:
                parsed = urlparse(url_str)
                
                # Sort query parameters for consistency
                if parsed.query:
                    query_dict = parse_qs(parsed.query, keep_blank_values=True)
                    # Sort keys and values for deterministic output
                    sorted_query = []
                    for key in sorted(query_dict.keys()):
                        vals = query_dict[key]
                        if isinstance(vals, list):
                            sorted_vals = sorted(set(vals)) if all(isinstance(v, str) for v in vals) else vals
                            sorted_query.extend([(key, val) for val in sorted_vals])
                        else:
                            sorted_query.append((key, vals))
                    
                    # Rebuild query string
                    query_string = urlencode(sorted_query)
                else:
                    query_string = ''
                
                normalized = urlunparse((
                    parsed.scheme,
                    parsed.netloc.lower(),
                    parsed.path,
                    parsed.params,
                    query_string,
                    parsed.fragment
                ))
                return normalized, warnings
            except Exception as e:
                # Always add warning for URL normalization failures
                warnings.append(f"URL normalization failed: {str(e)}")
                return url_str, warnings
        
        elif strategy == CleaningStrategy.DECODE_HTML:
            # Decode HTML entities
            try:
                decoded = html.unescape(str(value))
                return decoded if decoded else None, warnings
            except Exception as e:
                warnings.append(f"HTML decoding failed: {str(e)}")
                return value, warnings
        
        elif strategy == CleaningStrategy.TYPE_CONVERSION:
            # Convert to specific type based on params['target_type']
            target_type = params.get('target_type', 'string')
            
            if target_type == 'int':
                try:
                    return int(float(str(value))), warnings
                except (ValueError, TypeError):
                    return None, warnings
            elif target_type == 'float':
                try:
                    return float(str(value)), warnings
                except (ValueError, TypeError):
                    return None, warnings
            elif target_type == 'decimal':
                try:
                    return Decimal(str(value)), warnings
                except InvalidOperation:
                    return None, warnings
            elif target_type == 'bool':
                value_str = str(value).lower()
                if value_str in ('true', '1', 'yes', 'on'):
                    return True, warnings
                elif value_str in ('false', '0', 'no', 'off'):
                    return False, warnings
                return None, warnings
            else:
                # Default: string conversion
                return str(value), warnings
        
        else:
            # Unknown strategy - return as-is
            warnings.append(f"Unknown cleaning strategy: {strategy}")
            return value, warnings
    
    except Exception as e:
        warnings.append(f"Cleaning failed with error: {str(e)}")
        return value, warnings

# =============================================================================
# VALIDATION FUNCTIONS
# =============================================================================

def validate_record(
    record: Dict[str, Any],
    validation_rule: ValidationRule
) -> Tuple[bool, List[str]]:
    """
    Validate a record against validation rules.
    
    Args:
        record: The record to validate (dict of field_name -> value)
        validation_rule: Validation rule to apply
        
    Returns:
        Tuple of (is_valid, warnings/errors)
    """
    errors = []
    
    # Check field validations
    for field_val in validation_rule.field_validations:
        field_name = field_val.get('field')
        required = field_val.get('required', False)
        allow_empty = field_val.get('allow_empty', True)
        
        if field_name not in record:
            if required:
                errors.append(f"Missing required field: {field_name}")
        else:
            value = record[field_name]
            # Check for empty values
            is_empty = (value is None or 
                       (isinstance(value, str) and not value.strip()) or
                       (isinstance(value, (list, dict)) and not value))
            
            if is_empty and required:
                errors.append(f"Field '{field_name}' cannot be empty")
            elif not allow_empty and is_empty:
                errors.append(f"Field '{field_name}' must have a value")
    
    # Check format rules
    for format_rule in validation_rule.format_rules:
        field_name = format_rule.get('field')
        rule_type = format_rule.get('type')
        error_msg = format_rule.get('error_msg', f"Invalid format for field: {field_name}")
        
        if field_name not in record:
            continue
        
        value = record[field_name]
        
        if rule_type == 'regex':
            pattern = format_rule.get('pattern')
            if pattern and isinstance(value, str):
                if not re.match(pattern, value):
                    errors.append(error_msg)
        
        elif rule_type == 'number_range':
            min_val = format_rule.get('min')
            max_val = format_rule.get('max')
            
            # Try to convert value to number
            try:
                num_value = float(value) if isinstance(value, str) else value
                
                if min_val is not None and num_value < min_val:
                    errors.append(error_msg)
                if max_val is not None and num_value > max_val:
                    errors.append(error_msg)
            except (ValueError, TypeError):
                errors.append(error_msg)
    
    is_valid = len(errors) == 0
    return is_valid, errors

# =============================================================================
# MAIN CLEANING AND VALIDATION PIPELINE
# =============================================================================

def clean_and_validate_items(
    items: List[Dict[str, Any]],
    cleaning_rules: Optional[Union[FieldCleaningRule, MultiFieldCleaningRule]] = None,
    validation_rule: Optional[ValidationRule] = None
) -> Dict[str, Any]:
    """
    Main pipeline for cleaning and validating items.
    
    Args:
        items: List of records to clean and validate
        cleaning_rules: Field-level cleaning rules (single or multi-field)
        validation_rule: Record-level validation rule
        
    Returns:
        Dict with keys:
        - valid_items: List of validated items
        - rejected_items: List of rejected items with reasons
        - warnings: List of non-fatal warnings
    """
    result = {
        'valid_items': [],
        'rejected_items': [],
        'warnings': []
    }
    
    if not items:
        return result
    
    # Normalize cleaning rules to list format
    cleaning_rule_list = []
    if cleaning_rules is not None:
        if isinstance(cleaning_rules, FieldCleaningRule):
            cleaning_rule_list = [cleaning_rules]
        elif isinstance(cleaning_rules, MultiFieldCleaningRule):
            cleaning_rule_list = cleaning_rules.rules
    
    # Process each item
    for idx, item in enumerate(items):
        cleaned_item = dict(item)  # Make a copy to avoid mutating original
        item_warnings = []
        
        # Apply field-level cleaning
        if cleaning_rule_list:
            for rule in cleaning_rule_list:
                field_name = rule.field_name
                strategy = rule.strategy
                params = rule.params
                required = rule.required
                
                if field_name not in cleaned_item:
                    continue
                
                value = cleaned_item[field_name]
                cleaned_value, cleaning_warnings = clean_field_value(value, strategy, params)
                item_warnings.extend(cleaning_warnings)
                
                # Only update if we got a value or the field is required
                if cleaned_value is not None or required:
                    cleaned_item[field_name] = cleaned_value
                else:
                    # Remove field if it became None and not required
                    if field_name in cleaned_item:
                        del cleaned_item[field_name]
        
        # Apply record-level validation
        is_valid = True
        validation_errors = []
        
        if validation_rule is not None:
            is_valid, validation_errors = validate_record(cleaned_item, validation_rule)
            item_warnings.extend(validation_errors)
        
        # Determine what to do with this item based on validation result
        if is_valid:
            result['valid_items'].append(cleaned_item)
            if item_warnings:
                result['warnings'].extend(item_warnings)
        else:
            rejection_info = {
                'item': cleaned_item,
                'errors': validation_errors,
                'warnings': [w for w in item_warnings if w not in validation_errors]
            }
            
            # Apply failure strategy
            strategy = validation_rule.failure_strategy if validation_rule else ValidationStrategy.DROP_ITEM
            
            if strategy == ValidationStrategy.DROP_ITEM:
                result['rejected_items'].append(rejection_info)
            elif strategy == ValidationStrategy.KEEP_WITH_WARNINGS:
                # Add to valid items but mark with warnings
                cleaned_item['_validation_warnings'] = validation_errors
                result['valid_items'].append(cleaned_item)
                if item_warnings:
                    result['warnings'].extend(item_warnings)
            elif strategy == ValidationStrategy.FAIL_STEP:
                # This would typically raise an exception in a real implementation
                # For this function, we'll just reject the item
                result['rejected_items'].append(rejection_info)
    
    return result

# =============================================================================
# UTILITY FUNCTIONS FOR INTEGRATION
# =============================================================================

def create_cleaning_rule_from_parsing_rule(
    parsing_rule: Dict[str, Any],
    field_name: str,
    required: bool = False
) -> FieldCleaningRule:
    """
    Create a cleaning rule from an existing parsing rule structure.
    
    This provides backward compatibility by allowing existing ParsingRule
    configurations to be used as cleaning rules.
    
    Args:
        parsing_rule: Dictionary representing a parsing rule (from ParsingRule)
        field_name: Name of the field this rule applies to
        required: Whether the field is required
        
    Returns:
        FieldCleaningRule instance
    """
    rule_type = parsing_rule.get('rule_type')
    expression = parsing_rule.get('expression', '')
    
    # Map parsing rule types to cleaning strategies
    strategy_map = {
        'css_selector': CleaningStrategy.COLLAPSE_WHITESPACE,
        'xpath': CleaningStrategy.COLLAPSE_WHITESPACE,
        'regex': CleaningStrategy.EXTRACT_NUMBER,  # Default for regex-based
        'text': CleaningStrategy.COLLAPSE_WHITESPACE,        'attribute': CleaningStrategy.TRIM,    }
    
    strategy = strategy_map.get(rule_type, CleaningStrategy.COLLAPSE_WHITESPACE)
    
    return FieldCleaningRule(
        field_name=field_name,
        strategy=strategy,
        expression=expression,
        required=required,
    )

    
    strategy = strategy_map.get(rule_type, CleaningStrategy.COLLAPSE_WHITESPACE)    
    return FieldCleaningRule(        field_name=field_name,        strategy=strategy,        expression=expression,        required=required,    )
