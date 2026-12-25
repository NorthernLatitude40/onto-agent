"""
Step Normalization Layer
========================

Pure function normalization layer for scraper pipeline steps.

This module provides:
1. Status/enabled field unification with clear priority rules
2. Conversion from legacy step formats to standardized internal format
3. Conversion from CrawlerStepsModel to internal format
4. Priority-based step source selection (crawler_steps > legacy steps)
5. Backward compatibility by preserving original fields

All functions are pure - they take inputs and return new outputs without side effects.
"""
from typing import Dict, List, Optional, Any, Union
import json
from datetime import datetime

from src.model.crawler_steps_model import CrawlerStepsModel
from src.model.scraper_step_models import ScraperStep


# =============================================================================
# CONSTANTS AND TYPE DEFINITIONS
# =============================================================================

ACTIVE_STATUS_VALUES = {"active", "enabled", "on", "true"}
INACTIVE_STATUS_VALUES = {"inactive", "disabled", "off", "false"}

InternalStepData = Dict[str, Any]
LegacyStepData = Dict[str, Any]


# =============================================================================
# STATUS/ENABLED UNIFICATION LOGIC
# =============================================================================

def is_step_enabled(enabled: Optional[bool], status: Optional[str]) -> bool:
    """
    Determine if a step is enabled based on enabled and status fields.
    
    Priority order:
    1. enabled=True always enables (highest priority)
    2. enabled=False always disables
    3. status='active'/'enabled'/'on'/'true' enables when no enabled field
    4. status='inactive'/'disabled'/'off'/'false' disables when no enabled field
    5. Default to True (enabled) when both are None/absent
    
    Args:
        enabled: Boolean flag for step enablement
        status: String status value ('active', 'inactive', etc.)
    
    Returns:
        bool: True if step should be enabled, False otherwise
    """
    # Priority 1 & 2: enabled field takes precedence
    if enabled is not None:
        return enabled
    
    # Priority 3 & 4: Check status string
    if isinstance(status, str):
        status_lower = status.lower()
        if status_lower in ACTIVE_STATUS_VALUES:
            return True
        elif status_lower in INACTIVE_STATUS_VALUES:
            return False
    
    # Priority 5: Default to enabled
    return True


def normalize_step_status(step_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize step status fields by adding 'is_active' based on enabled/status.
    
    This function preserves all original fields while adding the normalized
    'is_active' field for internal use. This allows backward compatibility
    with existing APIs that expect 'enabled' or 'status' fields.
    
    Args:
        step_data: Dictionary containing step data (may have 'enabled', 'status')
    
    Returns:
        Dict[str, Any]: Copy of input with 'is_active' added
    """
    # Create a copy to avoid mutating input
    result = dict(step_data)
    
    # Determine enabled status using priority rules
    enabled = step_data.get("enabled")
    status = step_data.get("status")
    is_active = is_step_enabled(enabled, status)
    
    # Add normalized field
    result["is_active"] = is_active
    
    return result


# =============================================================================
# CRAWLER STEPS CONVERSION
# =============================================================================

def convert_crawler_step_to_internal(
    crawler_step: CrawlerStepsModel,
    include_disabled: bool = False,
) -> Optional[InternalStepData]:
    """
    Convert a CrawlerStepsModel instance to internal step format.
    
    Args:
        crawler_step: CrawlerStepsModel instance
        include_disabled: If True, include disabled steps; otherwise exclude them
    
    Returns:
        Optional[InternalStepData]: Internal step data dict, or None if excluded
    """
    # Skip disabled steps unless explicitly requested
    if not crawler_step.enabled and not include_disabled:
        return None
    
    # Convert to internal format
    internal_step = {
        "id": str(crawler_step.id),
        "name": crawler_step.name,
        "target_type": crawler_step.target_type,
        "target_url": crawler_step.target_url,
        "config": crawler_step.config or {},
        "enabled": crawler_step.enabled,
    }

    # Add optional fields if present (using getattr to avoid AttributeError)
    if hasattr(crawler_step, 'description') and crawler_step.description:
        internal_step["description"] = crawler_step.description
    if hasattr(crawler_step, 'order') and crawler_step.order:
        internal_step["order"] = crawler_step.order
    if crawler_step.created_at:
        internal_step["created_at"] = crawler_step.created_at.isoformat()
    if crawler_step.updated_at:
        internal_step["updated_at"] = crawler_step.updated_at.isoformat()
    
    return internal_step


# =============================================================================
# LEGACY STEPS CONVERSION
# =============================================================================

def convert_legacy_step_to_internal(legacy_step: LegacyStepData) -> InternalStepData:
    """
    Convert legacy step format to internal standardized format.
    
    Handles various legacy field names and converts them to the current schema.
    
    Args:
        legacy_step: Dictionary containing legacy step data
    
    Returns:
        InternalStepData: Standardized internal step format
    """
    # Map legacy fields to internal format
    internal_step = {
        "name": legacy_step.get("step_name", legacy_step.get("name", "Unnamed Step")),
        "mode": legacy_step.get("scrape_mode", legacy_step.get("mode", "api")),
        "target_url": legacy_step.get("url", legacy_step.get("target_url", "")),
        "method": legacy_step.get("method", "GET"),
        "params": legacy_step.get("params", {}),
        "headers": legacy_step.get("headers", {}),
        "delay": legacy_step.get("timeout", 10),  # Legacy uses 'timeout', internal uses 'delay'
        "is_active": legacy_step.get("is_active", True),
    }
    
    # Handle parsing rules
    if "parsing_rules" in legacy_step:
        internal_step["parsing_rules"] = legacy_step["parsing_rules"]
    
    # Handle retry configuration
    if "retry_config" in legacy_step:
        internal_step["retry_config"] = legacy_step["retry_config"]
    
    # Handle authentication
    if "auth" in legacy_step:
        internal_step["auth"] = legacy_step["auth"]
    
    return internal_step


# =============================================================================
# PIPELINE STEP NORMALIZATION
# =============================================================================

def normalize_pipeline_steps(
    config: Dict[str, Any],
    crawler_steps: Optional[List[CrawlerStepsModel]] = None,
) -> List[InternalStepData]:
    """
    Normalize pipeline steps from various sources into standardized format.
    
    Priority order for step sources:
    1. crawler_steps (if provided, use these with ordering)
    2. legacy JSON steps in config['steps']
    3. single-layer container/field settings
    
    Args:
        config: Scraper configuration dictionary
        crawler_steps: Optional list of CrawlerStepsModel instances (highest priority)
    
    Returns:
        List[InternalStepData]: List of normalized internal step data
    """
    steps = []
    
    # Priority 1: Use crawler_steps if provided
    if crawler_steps is not None and len(crawler_steps) > 0:
        # Sort by order field, then by id as fallback
        sorted_steps = sorted(
            crawler_steps,
            key=lambda s: (s.order or 0, s.id),
        )
        
        for crawler_step in sorted_steps:
            internal_step = convert_crawler_step_to_internal(crawler_step)
            if internal_step is not None:
                steps.append(internal_step)
        
        return steps
    
    # Priority 2: Check for legacy JSON steps in config['steps']
    if "steps" in config and isinstance(config["steps"], list):
        legacy_steps = config["steps"]
        
        if len(legacy_steps) > 0:
            # Convert each legacy step to internal format
            for legacy_step in legacy_steps:
                if isinstance(legacy_step, dict):
                    internal_step = convert_legacy_step_to_internal(legacy_step)
                    steps.append(internal_step)
                else:
                    # Handle non-dict items (should not happen but be defensive)
                    continue
            
            return steps
    
    # Priority 3: Check for single-layer container/field settings
    # This handles cases where steps might be stored in different locations
    # or in a flattened structure
    step_sources = [
        ("steps", config.get("steps")),
        ("scraper_steps", config.get("scraper_steps")),
        ("pipeline_steps", config.get("pipeline_steps")),
    ]
    
    for field_name, value in step_sources:
        if isinstance(value, list) and len(value) > 0:
            # Convert each item to internal format
            for item in value:
                if isinstance(item, dict):
                    # Try to convert as legacy step first
                    try:
                        internal_step = convert_legacy_step_to_internal(item)
                        steps.append(internal_step)
                    except (KeyError, TypeError):
                        # If that fails, create a minimal step from available data
                        internal_step = {
                            "name": item.get("name", f"Step from {field_name}"),
                            "mode": item.get("mode", "api"),
                            "target_url": item.get("url", item.get("target_url", "")),
                            "is_active": True,
                        }
                        steps.append(internal_step)
                elif isinstance(item, str):
                    # Handle string-based step definitions
                    internal_step = {
                        "name": item,
                        "mode": "api",
                        "target_url": "",
                        "is_active": True,
                    }
                    steps.append(internal_step)
    
    return steps


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def create_step_from_normalized_data(
    normalized_data: InternalStepData,
) -> ScraperStep:
    """
    Create a ScraperStepBase instance from normalized internal data.
    
    This is useful for creating step objects that can be used in the pipeline
    after normalization has been performed.
    
    Args:
        normalized_data: Normalized internal step data
    
    Returns:
        ScraperStepBase: Step object ready for use in pipeline
    """
    return ScraperStep(**normalized_data)


def get_step_order_key(step_data: Union[InternalStepData, CrawlerStepsModel]) -> int:
    """
    Get the order key for sorting steps.
    
    Args:
        step_data: Either internal step data dict or CrawlerStepsModel instance
    
    Returns:
        int: Order value (0 if not specified)
    """
    if isinstance(step_data, dict):
        return step_data.get("order", 0)
    elif isinstance(step_data, CrawlerStepsModel):
        return step_data.order or 0
    else:
        return 0
