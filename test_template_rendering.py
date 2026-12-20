#!/usr/bin/env python3
"""Test script to verify template rendering in test_step_request endpoint."""

import sys
sys.path.insert(0, '/workspaces/langgraph_workspace/src')

from datetime import datetime, timezone
from api.v1.endpoints.test_step_request import _simple_interpolate, _interpolate

def test_simple_interpolate():
    """Test the _simple_interpolate function."""
    print("Testing _simple_interpolate...")
    
    # Test basic today template
    result = _simple_interpolate("{{today}}", {})
    assert isinstance(result, str) and len(result) == 10, f"Expected YYYY-MM-DD format, got: {result}"
    print(f"✓ {{today}} -> {result}")
    
    # Test today with offset
    result = _simple_interpolate("{{today+19}}", {})
    assert isinstance(result, str) and len(result) == 10, f"Expected YYYY-MM-DD format, got: {result}"
    print(f"✓ {{today+19}} -> {result}")
    
    # Test today with offset and custom format
    result = _simple_interpolate("{{today+15|%Y-%m-%dT11:00:00}}", {})
    assert "T11:00:00" in result, f"Expected time format, got: {result}"
    print(f"✓ {{today+15|%Y-%m-%dT11:00:00}} -> {result}")
    
    # Test today with offset and different custom format
    result = _simple_interpolate("{{today+19|%Y-%m-%dT12:00:00}}", {})
    assert "T12:00:00" in result, f"Expected time format, got: {result}"
    print(f"✓ {{today+19|%Y-%m-%dT12:00:00}} -> {result}")
    
    # Test non-template string (should be unchanged)
    result = _simple_interpolate("https://example.com/api", {})
    assert result == "https://example.com/api", f"Non-template string should be unchanged"
    print(f"✓ Non-template string unchanged: {result}")
    
    print("All _simple_interpolate tests passed!\n")

def test_interpolate_recursive():
    """Test the recursive _interpolate function."""
    print("Testing recursive _interpolate...")
    
    # Test with dict
    data = {
        "url": "https://api.example.com?date={{today}}",
        "headers": {
            "Authorization": "Bearer token",
            "X-Date": "{{today+1}}"
        },
        "params": {
            "start_date": "{{today}}",
            "end_date": "{{today+7|%Y-%m-%dT00:00:00}}"
        }
    }
    
    result = _interpolate(data)
    
    # Verify URL was interpolated
    assert "{{today}}" not in result["url"], f"URL should be interpolated, got: {result['url']}"
    print(f"✓ URL interpolated: {result['url']}")
    
    # Verify headers were interpolated
    assert "{{today+1}}" not in result["headers"]["X-Date"], f"Header should be interpolated"
    print(f"✓ Headers interpolated: X-Date={result['headers']['X-Date']}")
    
    # Verify params were interpolated
    assert "{{today}}" not in result["params"]["start_date"], f"Param should be interpolated"
    assert "T00:00:00" in result["params"]["end_date"], f"Custom format should work"
    print(f"✓ Params interpolated: start_date={result['params']['start_date']}")
    print(f"✓ Params interpolated: end_date={result['params']['end_date']}")
    
    # Test with list
    data_with_list = {
        "body": [
            {"date": "{{today}}"},
            {"date": "{{today+1}}"}