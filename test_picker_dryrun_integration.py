#!/usr/bin/env python3
"""
测试脚本：验证picker sessions与dry-run API的集成
"""
import sys
sys.path.insert(0, ".")

from src.api.v1.endpoints.picker_routes import (
    create_picker_session,
    submit_selector,
    convert_session_to_dry_run_payload,
)
import json


def test_conversion_logic():
    """测试选择器转换逻辑"""
    print("=" * 80)
    print("Testing Picker Session to Dry-Run Payload Conversion")
    print("=" * 80)
    
    # 模拟创建会话
    session_data = {
        "target_url": "https://example.com/products",
        "field_keys": ["title", "price", "detail_link"]
    }
    
    print("\n1. Creating picker session...")
    session_response = create_picker_session(session_data)
    session_id = session_response.session_id
    print(f"   ✓ Session created: {session_id}")
    print(f"   ✓ Launch URL: {session_response.launch_url}")
    
    # 模拟提交选择器（带容器路径）
    print("\n2. Submitting selectors with container paths...")
    
    selectors_data = [
        {
            "session_id": session_id,
            "page_url": "https://example.com/products",
            "field_key": "title",
            "css_selector": "article.product_pod > .product-title",
            "attr": None,
            "sample_texts": ["Product 1", "Product 2"],
            "match_count": 5
        },
        {
            "session_id": session_id,
            "page_url": "https://example.com/products",
            "field_key": "price",
            "css_selector": "article.product_pod > .product-price",
            "attr": None,
            "sample_texts": ["$100", "$200"],
            "match_count": 5
        },
        {
            "session_id": session_id,
            "page_url": "https://example.com/products",
            "field_key": "detail_link",
            "css_selector": "article.product_pod > a.product-link",
            "attr": "href",
            "sample_texts": ["/product/1", "/product/2"],
            "match_count": 5
        }
    ]
    
    for selector in selectors_data:
        response = submit_selector(selector)
        print(f"   ✓ Submitted {selector['field_key']}: status={response.status}")
    
    # 转换为Dry-Run负载
    print("\n3. Converting to dry-run payload...")
    payload_response = convert_session_to_dry_run_payload(session_id)
    
    print(f"   ✓ Target URL: {payload_response.target_url}")
    print(f"   ✓ Container Selector: {payload_response.container_selector}")
    print(f"   ✓ Timeout: {payload_response.timeout}")
    print(f"   ✓ Limit: {payload_response.limit}")
    
    print("\n4. Field Mappings:")
    for i, mapping in enumerate(payload_response.field_mappings, 1):
        print(f"   {i}. source_key={mapping['source_key']}, "
              f"target_field={mapping['target_field']}, type={mapping['type']}",
              end="")
        if 'attr' in mapping:
            print(f", attr={mapping['attr']}")
        else:
            print()
    
    # 验证转换结果
    print("\n5. Validation:")
    assert payload_response.container_selector == "article.product_pod", \
        f"Expected container 'article.product_pod', got '{payload_response.container_selector}'"
    assert len(payload_response.field_mappings) == 3, \
        f"Expected 3 mappings, got {len(payload_response.field_mappings)}"
    
    # 检查字段映射
    mapping_dict = {m['target_field']: m for m in payload_response.field_mappings}
    assert 'title' in mapping_dict, "Missing title mapping"
    assert 'price' in mapping_dict, "Missing price mapping"
    assert 'detail_link' in mapping_dict, "Missing detail_link mapping"
    
    # 检查attr字段
    assert mapping_dict['detail_link'].get('attr') == 'href', \
        "detail_link should have attr='href'"
    
    print("   ✓ All validations passed!")
    
    # 打印JSON输出（用于文档）
    print("\n6. Example Dry-Run Payload (for documentation):")
    print(json.dumps(payload_response.dict(), indent=2))
    
    return payload_response


def test_without_container():
    """测试不带容器路径的选择器"""
    print("\n" + "=" * 80)
    print("Testing Conversion WITHOUT Container Paths")
    print("=" * 80)
    
    # 创建会话
    session_data = {
        "target_url": "https://example.com/simple",
        "field_keys": ["title", "price"]
    }
    
    session_response = create_picker_session(session_data)
    session_id = session_response.session_id
    print(f"\n✓ Session created: {session_id}")
    
    # 提交简单选择器（无容器路径）
    selectors_data = [
        {
            "session_id": session_id,
            "page_url": "https://example.com/simple",
            "field_key": "title",
            "css_selector": ".product-title",
            "attr": None,
            "sample_texts": ["Title 1"],
            "match_count": 3
        },
        {
            "session_id": session_id,
            "page_url": "https://example.com/simple",
            "field_key": "price",
            "css_selector": ".product-price",
            "attr": None,
            "sample_texts": ["$99"],
            "match_count": 3
        }
    ]
    
    for selector in selectors_data:
        submit_selector(selector)
    
    # 转换为Dry-Run负载
    payload_response = convert_session_to_dry_run_payload(session_id)
    
    print(f"\n✓ Container Selector: {payload_response.container_selector}")
    assert payload_response.container_selector is None, \
        "Should not have container selector when no paths are used"
    
    for mapping in payload_response.field_mappings:
        print(f"  - {mapping['source_key']} -> {mapping['target_field']}")
    
    print("\n✓ Test passed!")


if __name__ == "__main__":
    try:
        # 清理现有会话（如果有）
        from src.api.v1.endpoints.picker_routes import picker_sessions
        picker_sessions.clear()
        
        print("\n" + "=" * 80)
        print("Picker Sessions to Dry-Run Integration Test Suite")
        print("=" * 80)
        
        # 测试1：带容器路径的选择器
        result1 = test_conversion_logic()
        
        # 测试2：不带容器路径的选择器
        test_without_container()
        
        print("\n" + "=" * 80)
        print("✓ ALL TESTS PASSED!")
        print("=" * 80)
        
    except Exception as e:
        print(f"\n✗ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)