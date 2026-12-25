"""
Unit tests for step_normalizer module.

Tests cover:
1. Status/enabled field unification
2. Legacy steps conversion to standardized format
3. CrawlerStepsModel normalization
4. Priority order for step sources
5. Field name mapping and backward compatibility
"""
import json
from typing import List, Dict, Any
import pytest

from src.scraper.step_normalizer import (
    is_step_enabled,
    normalize_step_status,
    convert_crawler_step_to_internal,
    convert_legacy_step_to_internal,
    normalize_pipeline_steps,
    create_step_from_normalized_data,
)
from src.model.crawler_steps_model import CrawlerStepsModel


# =============================================================================
# TEST DATA FACTORIES
# =============================================================================

def make_crawler_step(
    id: int = 1,
    name: str = "Test Step",
    target_type: str = "api",
    target_url: str = "https://example.com/api",
    config: Dict[str, Any] = None,
    enabled: bool = True,
) -> CrawlerStepsModel:
    """Create a test CrawlerStepsModel instance."""
    return CrawlerStepsModel(
        id=id,
        scraper_config_id=1,
        name=name,
        target_type=target_type,
        target_url=target_url,
        config=config or {},
        enabled=enabled,
    )


def make_legacy_step(
    step_name: str = "Legacy Step",
    scrape_mode: str = "api",
    url: str = "https://example.com/api",
    method: str = "GET",
    params: Dict[str, Any] = None,
    headers: Dict[str, Any] = None,
    timeout: int = 10,
    is_active: bool = True,
) -> Dict[str, Any]:
    """Create a test legacy step dictionary."""
    return {
        "step_name": step_name,
        "scrape_mode": scrape_mode,
        "url": url,
        "method": method,
        "params": params or {},
        "headers": headers or {},
        "timeout": timeout,
        "is_active": is_active,
    }


def make_config_with_legacy_steps(
    steps: List[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create a test config with legacy steps."""
    return {
        "id": 1,
        "name": "Test Config",
        "target_url": "https://example.com",
        "steps": steps or [],
    }


# =============================================================================
# TEST: Status/Enabled Unification
# =============================================================================

class TestStatusEnabledUnification:
    """Test status and enabled field unification logic."""

    def test_enabled_true_takes_priority(self):
        """enabled=True should override any status value."""
        assert is_step_enabled(enabled=True, status="inactive") == True
        assert is_step_enabled(enabled=True, status=None) == True

    def test_enabled_false_takes_priority(self):
        """enabled=False should override any status value."""
        assert is_step_enabled(enabled=False, status="active") == False
        assert is_step_enabled(enabled=False, status=None) == False

    def test_status_active_when_no_enabled(self):
        """status='active' should enable when no enabled field."""
        assert is_step_enabled(enabled=None, status="active") == True
        assert is_step_enabled(enabled=None, status="ACTIVE") == True  # Case insensitive

    def test_status_inactive_when_no_enabled(self):
        """status='inactive' should disable when no enabled field."""
        assert is_step_enabled(enabled=None, status="inactive") == False
        assert is_step_enabled(enabled=None, status="INACTIVE") == False  # Case insensitive

    def test_status_variants(self):
        """Test various status string values."""
        # Active variants
        for status in ["active", "enabled", "on", "true"]:
            assert is_step_enabled(enabled=None, status=status) == True
        
        # Inactive variants
        for status in ["inactive", "disabled", "off", "false"]:
            assert is_step_enabled(enabled=None, status=status) == False

    def test_default_to_enabled(self):
        """Default to True when both enabled and status are None."""
        assert is_step_enabled(enabled=None, status=None) == True

    def test_normalize_step_status_preserves_fields(self):
        """normalize_step_status should preserve all original fields."""
        step_data = {
            "id": "1",
            "name": "Test Step",
            "enabled": False,
            "status": "active",
            "other_field": "value",
        }
        
        result = normalize_step_status(step_data)
        assert result["id"] == "1"
        assert result["name"] == "Test Step"
        assert result["enabled"] == False  # Original preserved
        assert result["status"] == "active"  # Original preserved
        assert result["other_field"] == "value"
        assert result["is_active"] == False  # Normalized from enabled=False

    def test_normalize_step_status_adds_is_active(self):
        """normalize_step_status should add is_active when not present."""
        step_data = {
            "name": "Test Step",
            "enabled": True,
        }
        
        result = normalize_step_status(step_data)
        assert result["is_active"] == True

    def test_normalize_step_status_with_only_status(self):
        """normalize_step_status should work with only status field."""
        step_data = {
            "name": "Test Step",
            "status": "inactive",
        }
        
        result = normalize_step_status(step_data)
        assert result["is_active"] == False


# =============================================================================
# TEST: CrawlerStepsModel Conversion
# =============================================================================

class TestCrawlerStepConversion:
    """Test conversion of CrawlerStepsModel to internal format."""

    def test_convert_enabled_crawler_step(self):
        """Convert an enabled crawler step."""
        crawler_step = make_crawler_step(
            id=1,
            name="API Step",
            target_type="api",
            target_url="https://example.com/api",
            config={"method": "POST", "params_json": {"key": "value"}},
            enabled=True,
        )
        
        result = convert_crawler_step_to_internal(crawler_step)
        assert result is not None
        assert result["id"] == "1"
        assert result["name"] == "API Step"
        assert result["target_type"] == "api"
        assert result["target_url"] == "https://example.com/api"
        assert result["config"]["method"] == "POST"
        assert result["enabled"] == True

    def test_convert_disabled_crawler_step_excluded_by_default(self):
        """Disabled crawler steps should be excluded by default."""
        crawler_step = make_crawler_step(enabled=False)
        
        result = convert_crawler_step_to_internal(crawler_step)
        assert result is None

    def test_convert_disabled_crawler_step_included_when_requested(self):
        """Disabled crawler steps should be included when include_disabled=True."""
        crawler_step = make_crawler_step(enabled=False, name="Disabled Step")
        
        result = convert_crawler_step_to_internal(crawler_step, include_disabled=True)
        assert result is not None
        assert result["name"] == "Disabled Step"
        assert result["enabled"] == False

    def test_convert_crawler_step_with_empty_config(self):
        """Convert crawler step with empty config."""
        crawler_step = make_crawler_step(config=None)
        
        result = convert_crawler_step_to_internal(crawler_step)
        assert result["config"] == {}


# =============================================================================
# TEST: Legacy Step Conversion
# =============================================================================

class TestLegacyStepConversion:
    """Test conversion of legacy step format to internal."""

    def test_convert_legacy_step_basic(self):
        """Convert basic legacy step."""
        legacy_step = make_legacy_step(
            step_name="Legacy API Step",
            scrape_mode="api",
            url="https://example.com/api",
            method="POST",
            timeout=30,
            is_active=True,
        )
        
        result = convert_legacy_step_to_internal(legacy_step)
        assert result["name"] == "Legacy API Step"
        assert result["mode"] == "api"
        assert result["target_url"] == "https://example.com/api"
        assert result["method"] == "POST"
        assert result["params"] == {}
        assert result["headers"] == {}
        assert result["delay"] == 30
        assert result["is_active"] == True

    def test_convert_legacy_step_with_params_and_headers(self):
        """Convert legacy step with params and headers."""
        legacy_step = make_legacy_step(
            params={"page": 1, "limit": 10},
            headers={"Authorization": "Bearer token"},
        )
        
        result = convert_legacy_step_to_internal(legacy_step)
        assert result["params"] == {"page": 1, "limit": 10}
        assert result["headers"] == {"Authorization": "Bearer token"}

    def test_convert_legacy_step_with_parsing_rules(self):
        """Convert legacy step with parsing rules."""
        legacy_step = make_legacy_step()
        legacy_step["parsing_rules"] = [{"name": "Extract price", "jsonpath": "$.price"}]
        
        result = convert_legacy_step_to_internal(legacy_step)
        assert result["parsing_rules"] == [{"name": "Extract price", "jsonpath": "$.price"}]