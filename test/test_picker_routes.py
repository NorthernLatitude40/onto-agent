"""
测试 picker_routes.py 中的转换为Dry-Run负载功能
"""
import pytest
from fastapi.testclient import TestClient
from src.api.v1.endpoints.picker_routes import router, picker_sessions


@pytest.fixture
def client():
    """创建测试客户端"""
    return TestClient(router)


@pytest.fixture
def setup_test_session():
    """设置测试会话"""
    # 清理现有会话
    picker_sessions.clear()
    
    yield
    
    # 清理
    picker_sessions.clear()


def test_convert_session_to_dry_run_payload_default_behavior(client, setup_test_session):
    """测试默认行为（allow_partial=False）：未完成会话应返回400错误"""
    # 创建会话
    response = client.post("/picker/sessions", json={
        "target_url": "https://example.com/products",
        "field_keys": ["title", "price", "detail_link"]
    })
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    
    # 提交一个选择器（会话状态为picking，未完成）
    response = client.post("/picker/submit", json={
        "session_id": session_id,
        "page_url": "https://example.com/products",
        "field_key": "title",
        "css_selector": ".product-title",
        "attr": None,
        "sample_texts": ["Product 1", "Product 2"],
        "match_count": 5
    })
    assert response.status_code == 200
    
    # 尝试转换为dry-run负载（未完成会话，默认allow_partial=False）
    response = client.post(f"/picker/sessions/{session_id}/to-dry-run-payload")
    assert response.status_code == 400
    assert "Session not completed yet" in response.json()["detail"]


def test_convert_session_to_dry_run_payload_allow_partial_no_selectors(client, setup_test_session):
    """测试allow_partial=True但没有选择器时应返回400错误"""
    # 创建会话
    response = client.post("/picker/sessions", json={
        "target_url": "https://example.com/products",
        "field_keys": ["title", "price", "detail_link"]
    })
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    
    # 尝试转换为dry-run负载（没有选择器，allow_partial=True）
    response = client.post(f"/picker/sessions/{session_id}/to-dry-run-payload", json={
        "allow_partial": True
    })
    assert response.status_code == 400
    assert response.json()["detail"] == "No selectors picked yet"


def test_convert_session_to_dry_run_payload_allow_partial_with_selectors(client, setup_test_session):
    """测试allow_partial=True且有选择器时应成功返回payload"""
    # 创建会话
    response = client.post("/picker/sessions", json={
        "target_url": "https://example.com/products",
        "field_keys": ["title", "price", "detail_link"]
    })
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    
    # 提交一个选择器（会话状态为picking，未完成）
    response = client.post("/picker/submit", json={
        "session_id": session_id,
        "page_url": "https://example.com/products",
        "field_key": "title",
        "css_selector": ".product-title",
        "attr": None,
        "sample_texts": ["Product 1", "Product 2"],
        "match_count": 5
    })
    assert response.status_code == 200
    
    # 转换为dry-run负载（部分字段，allow_partial=True）
    response = client.post(f"/picker/sessions/{session_id}/to-dry-run-payload", json={
        "allow_partial": True
    })
    assert response.status_code == 200
    
    # 验证响应结构
    data = response.json()
    assert data["target_url"] == "https://example.com/products"
    assert isinstance(data["field_mappings"], list)
    assert len(data["field_mappings"]) == 1
    assert data["field_mappings"][0]["target_field"] == "title"


def test_convert_session_to_dry_run_payload_allow_partial_false_explicit(client, setup_test_session):
    """测试显式设置allow_partial=False时应与默认行为一致"""
    # 创建会话
    response = client.post("/picker/sessions", json={
        "target_url": "https://example.com/products",
        "field_keys": ["title", "price", "detail_link"]
    })
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    
    # 提交一个选择器（会话状态为picking，未完成）
    response = client.post("/picker/submit", json={
        "session_id": session_id,
        "page_url": "https://example.com/products",
        "field_key": "title",
        "css_selector": ".product-title",
        "attr": None,
        "sample_texts": ["Product 1", "Product 2"],
        "match_count": 5
    })
    assert response.status_code == 200
    
    # 尝试转换为dry-run负载（显式allow_partial=False）
    response = client.post(f"/picker/sessions/{session_id}/to-dry-run-payload", json={
        "allow_partial": False
    })
    assert response.status_code == 400
    assert "Session not completed yet" in response.json()["detail"]


def test_convert_session_to_dry_run_payload_completed_session(client, setup_test_session):
    """测试完成的会话在任何allow_partial设置下都应成功"""
    # 创建会话
    response = client.post("/picker/sessions", json={
        "target_url": "https://example.com/products",
        "field_keys": ["title", "price"]  # 只有2个字段，更容易完成
    })
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    
    # 提交所有选择器（会话状态将变为completed）
    for field_key in ["title", "price"]:
        response = client.post("/picker/submit", json={
            "session_id": session_id,
            "page_url": "https://example.com/products",
            "field_key": field_key,
            "css_selector": f".product-{field_key}",
            "attr": None,
            "sample_texts": ["Product 1", "Product 2"],
            "match_count": 5
        })
        assert response.status_code == 200
    
    # 验证会话已完成
    response = client.get(f"/picker/sessions/{session_id}")
    assert response.json()["status"] == "completed"
    
    # 转换为dry-run负载（allow_partial=False，默认行为）
    response = client.post(f"/picker/sessions/{session_id}/to-dry-run-payload")
    assert response.status_code == 200
    data = response.json()
    assert len(data["field_mappings"]) == 2
    
    # 转换为dry-run负载（allow_partial=True）
    response = client.post(f"/picker/sessions/{session_id}/to-dry-run-payload", json={
        "allow_partial": True
    })
    assert response.status_code == 200
    data = response.json()
    assert len(data["field_mappings"]) == 2
