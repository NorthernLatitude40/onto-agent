#!/usr/bin/env python3
"""
单元测试：仅测试选择器转换逻辑（不依赖FastAPI）
"""
import json
from typing import Dict, List


def extract_container_and_field_mappings(selectors: List[Dict]) -> tuple:
    """
    从选择器列表中提取容器选择器和字段映射
    这是convert_session_to_dry_run_payload函数的核心逻辑
    """
    container_selectors = set()
    field_mappings = []
    
    for selector in selectors:
        css_selector = selector.get('css_selector', '')
        field_key = selector.get('field_key')
        attr = selector.get('attr')
        
        # 提取容器选择器（第一个 > 之前的部分）
        if '>' in css_selector:
            container_part, _ = css_selector.split('>', 1)
            container_selectors.add(container_part.strip())
            source_key = css_selector
        else:
            # 无容器路径，使用完整选择器作为source_key
            source_key = css_selector
        
        # 创建字段映射
        mapping = {
            'source_key': source_key,
            'target_field': field_key,
            'type': 'css_selector'
        }
        
        if attr:
            mapping['attr'] = attr
        
        field_mappings.append(mapping)
    
    # 确定容器选择器（如果有多个，使用第一个）
    container_selector = None
    if container_selectors:
        container_selector = sorted(container_selectors)[0]
        print(f"Found multiple container selectors: {container_selectors}. Using first one: {container_selector}")
    
    return container_selector, field_mappings


def test_with_container_paths():
    """测试带容器路径的选择器"""
    print("=" * 80)
    print("Test 1: Selectors WITH container paths")
    print("=" * 80)
    
    selectors = [
        {
            'css_selector': 'article.product_pod > .product-title',
            'field_key': 'title',
            'attr': None
        },
        {
            'css_selector': 'article.product_pod > .product-price',
            'field_key': 'price',
            'attr': None
        },
        {
            'css_selector': 'article.product_pod > a.product-link',
            'field_key': 'detail_link',
            'attr': 'href'
        }
    ]
    
    container, mappings = extract_container_and_field_mappings(selectors)
    
    print(f"\nContainer Selector: {container}")
    assert container == 'article.product_pod', f"Expected 'article.product_pod', got '{container}'"
    
    print("\nField Mappings:")
    for m in mappings:
        print(f"  - source_key={m['source_key']}, target_field={m['target_field']}", end="")
        if 'attr' in m:
            print(f", attr={m['attr']}")
        else:
            print()
    
    assert len(mappings) == 3, f"Expected 3 mappings, got {len(mappings)}"
    
    # 验证字段映射
    mapping_dict = {m['target_field']: m for m in mappings}
    assert 'title' in mapping_dict
    assert 'price' in mapping_dict
    assert 'detail_link' in mapping_dict
    assert mapping_dict['detail_link']['attr'] == 'href'
    
    print("\n✓ Test 1 PASSED!")
    return mappings


def test_without_container_paths():
    """测试不带容器路径的选择器"""
    print("\n" + "=" * 80)
    print("Test 2: Selectors WITHOUT container paths")
    print("=" * 80)
    
    selectors = [
        {
            'css_selector': '.product-title',
            'field_key': 'title',
            'attr': None
        },
        {
            'css_selector': '.product-price',
            'field_key': 'price',
            'attr': None
        }
    ]
    
    container, mappings = extract_container_and_field_mappings(selectors)
    
    print(f"\nContainer Selector: {container}")
    assert container is None, f"Expected None, got '{container}'"
    
    print("\nField Mappings:")
    for m in mappings:
        print(f"  - source_key={m['source_key']}, target_field={m['target_field']}")
    
    assert len(mappings) == 2, f"Expected 2 mappings, got {len(mappings)}"
    
    # 验证source_key保持不变
    assert mappings[0]['source_key'] == '.product-title'
    assert mappings[1]['source_key'] == '.product-price'
    
    print("\n✓ Test 2 PASSED!")


def test_mixed_selectors():
    """测试混合选择器（部分有容器路径，部分没有）"""
    print("\n" + "=" * 80)
    print("Test 3: Mixed selectors (some with container, some without)")
    print("=" * 80)
    
    selectors = [
        {
            'css_selector': 'article.product_pod > .product-title',
            'field_key': 'title',
            'attr': None
        },
        {
            'css_selector': '.standalone-price',  # 无容器路径
            'field_key': 'price',
            'attr': None
        }
    ]
    
    container, mappings = extract_container_and_field_mappings(selectors)
    
    print(f"\nContainer Selector: {container}")
    assert container == 'article.product_pod', f"Expected 'article.product_pod', got '{container}'"
    
    print("\nField Mappings:")
    for m in mappings:
        print(f"  - source_key={m['source_key']}, target_field={m['target_field']}")
    
    # title应该有容器路径
    assert mappings[0]['source_key'] == 'article.product_pod > .product-title'
    # price应该保持不变（无容器路径）
    assert mappings[1]['source_key'] == '.standalone-price'
    
    print("\n✓ Test 3 PASSED!")


def test_multiple_containers():
    """测试多个不同的容器选择器（应该使用第一个）"""
    print("\n" + "=" * 80)
    print("Test 4: Multiple different container selectors (should use first)")
    print("=" * 80)
    
    selectors = [
        {
            'css_selector': '.container1 > .title',
            'field_key': 'title',
            'attr': None
        },
        {
            'css_selector': '.container2 > .price',
            'field_key': 'price',
            'attr': None
        }
    ]
    
    container, mappings = extract_container_and_field_mappings(selectors)
    
    print(f"\nContainer Selector: {container}")
    # 应该使用第一个容器选择器
    assert container == '.container1', f"Expected '.container1', got '{container}'"
    
    print("\n✓ Test 4 PASSED!")


if __name__ == "__main__":
    try:
        test_with_container_paths()
        test_without_container_paths()
        test_mixed_selectors()
        test_multiple_containers()
        
        print("\n" + "=" * 80)
        print("✓ ALL TESTS PASSED!")
        print("=" * 80)
        
    except AssertionError as e:
        print(f"\n✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
    except Exception as e:
        print(f"\n✗ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        exit(1)