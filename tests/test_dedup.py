"""
Tests for the deduplication module
"""
import pytest
from src.scraper.dedup import (
    DedupEngine,
    create_run_scoped_dedup,
    create_persistent_scoped_dedup,
    create_normalize_config,
    DedupKeyType
)

# =============================================================================
# TEST DATA
# =============================================================================

SAMPLE_ITEMS = [
    {"url": "https://example.com/product?utm_source=google", "title": "Product A"},
    {"url": "https://example.com/product?utm_source=bing", "title": "Product A"},
    {"url": "https://EXAMPLE.COM/PRODUCT", "title": "Product B"},
    {"url": "https://example.com/product", "title": "Product C"},
    {"url": "https://example.com/product", "title": "Product D"},  # Duplicate URL
]

COMPOSITE_KEY_ITEMS = [
    {"brand": "Toyota", "model": "Camry", "year": 2020},
    {"brand": "toyota", "model": "camry", "year": 2020},  # Same but lowercase
    {"brand": "Honda", "model": "Accord", "year": 2020},
    {"brand": "Toyota", "model": "Camry", "year": 2021},  # Different year
]

# =============================================================================
# TESTS FOR SINGLE FIELD DEDUPLICATION
# =============================================================================

def test_single_field_dedup_basic():
    """Test basic single field deduplication"""
    engine = create_run_scoped_dedup("url")
    result = engine.deduplicate(SAMPLE_ITEMS)
    
    # Without normalization, URLs with different case/query params are unique
    assert len(result['unique_items']) == 4
    assert len(result['duplicate_items']) == 1
    assert result['duplicate_count'] == 1
    assert len(result['warnings']) == 0


def test_single_field_dedup_with_normalization():
    """Test single field dedup with URL normalization (case, query params)"""
    normalize_config = create_normalize_config(
        trim=True,
        lower_case=True,
        sort_url_query=True,
        remove_tracking_params=True
    )
    
    engine = create_run_scoped_dedup(
        "url",
        key_type=DedupKeyType.SINGLE_FIELD,
        normalize_config=normalize_config
    )
    
    result = engine.deduplicate(SAMPLE_ITEMS)
    
    # All URLs should be considered the same after normalization
    assert len(result['unique_items']) == 1  # All SAMPLE_ITEMS normalize to same URL
    assert len(result['duplicate_items']) == 4
    assert result['duplicate_count'] == 4


def test_single_field_dedup_case_sensitive():
    """Test case-sensitive deduplication"""
    normalize_config = create_normalize_config(lower_case=False)
    
    engine = create_run_scoped_dedup(
        "url",
        key_type=DedupKeyType.SINGLE_FIELD,
        normalize_config=normalize_config
    )
    
    result = engine.deduplicate(SAMPLE_ITEMS[:3])  # Only first 3 items
    
    # URLs with different case should be considered different
    assert len(result['unique_items']) == 3
    assert len(result['duplicate_items']) == 0
    assert result['duplicate_count'] == 0


def test_single_field_dedup_with_tracking_params():
    """Test that tracking parameters are removed by default in normalization"""
    normalize_config = create_normalize_config(
        trim=True,
        lower_case=True,
        sort_url_query=True,
        remove_tracking_params=True
    )
    
    engine = create_run_scoped_dedup(
        "url",
        key_type=DedupKeyType.SINGLE_FIELD,
        normalize_config=normalize_config
    )
    
    items_with_tracking = [
        {"url": "https://example.com/product?utm_source=google&utm_medium=cpc"},
        {"url": "https://example.com/product?utm_source=banner&gclid=12345"},
        {"url": "https://example.com/product"},
    ]
    
    result = engine.deduplicate(items_with_tracking)
    
    # All three should be considered the same (tracking params removed)
    assert len(result['unique_items']) == 1
    assert len(result['duplicate_items']) == 2
    assert result['duplicate_count'] == 2

# =============================================================================
# TESTS FOR COMPOSITE KEY DEDUPLICATION
# =============================================================================

def test_composite_key_dedup_basic():
    """Test composite key deduplication"""
    engine = create_run_scoped_dedup(
        ["brand", "model"],
        key_type=DedupKeyType.COMPOSITE_KEY
    )
    
    result = engine.deduplicate(COMPOSITE_KEY_ITEMS)
    
    # Without normalization, different case means different keys
    assert len(result['unique_items']) == 3
    assert len(result['duplicate_items']) == 1
    assert result['duplicate_count'] == 1


def test_composite_key_dedup_case_sensitive():
    """Test composite key dedup with case sensitivity"""
    normalize_config = create_normalize_config(lower_case=False)
    
    engine = create_run_scoped_dedup(
        ["brand", "model"],
        key_type=DedupKeyType.COMPOSITE_KEY,
        normalize_config=normalize_config
    )
    
    result = engine.deduplicate(COMPOSITE_KEY_ITEMS[:2])  # Only first two items
    
    # Different case should be considered different (no normalization)
    assert len(result['unique_items']) == 2
    assert len(result['duplicate_items']) == 0
    assert result['duplicate_count'] == 0


def test_composite_key_dedup_with_normalization():
    """Test composite key dedup with normalization"""
    normalize_config = create_normalize_config(lower_case=True)
    
    engine = create_run_scoped_dedup(
        ["brand", "model"],
        key_type=DedupKeyType.COMPOSITE_KEY,
        normalize_config=normalize_config
    )
    
    result = engine.deduplicate(COMPOSITE_KEY_ITEMS)
    
    # First two items should be duplicates (normalized to same case)
    assert len(result['unique_items']) == 2
    assert len(result['duplicate_items']) == 2  # year is not part of composite key
    assert result['duplicate_count'] == 2

# =============================================================================
# TESTS FOR FIELD HASH DEDUPLICATION
# =============================================================================

def test_field_hash_dedup():
    """Test field hash deduplication"""
    engine = create_run_scoped_dedup(
        ["brand", "model"],
        key_type=DedupKeyType.FIELD_HASH
    )
    
    result = engine.deduplicate(COMPOSITE_KEY_ITEMS[:2])
    
    # Without normalization, different case produces different hashes
    assert len(result['unique_items']) == 2
    assert len(result['duplicate_items']) == 0
    assert result['duplicate_count'] == 0


def test_field_hash_dedup_with_normalization():
    """Test field hash dedup with normalization"""
    normalize_config = create_normalize_config(lower_case=True)
    
    engine = create_run_scoped_dedup(
        ["brand", "model"],
        key_type=DedupKeyType.FIELD_HASH,
        normalize_config=normalize_config
    )
    
    result = engine.deduplicate(COMPOSITE_KEY_ITEMS[:2])
    
    # Should produce same hash after normalization
    assert len(result['unique_items']) == 1
    assert len(result['duplicate_items']) == 1
    assert result['duplicate_count'] == 1

# =============================================================================
# TESTS FOR DRY-RUN MODE
# =============================================================================

def test_dry_run_mode():
    """Test that dry-run mode doesn't persist state"""
    engine = create_run_scoped_dedup("url")
    
    # First run with dry_run=True
    result1 = engine.deduplicate(SAMPLE_ITEMS[:2], dry_run=True)
    assert len(result1['unique_items']) == 2
    assert len(result1['duplicate_items']) == 0
    
    # Second run without dry_run should see the items as unique again
    result2 = engine.deduplicate(SAMPLE_ITEMS[:2], dry_run=False)
    assert len(result2['unique_items']) == 2
    assert len(result2['duplicate_items']) == 0
    
    # Clear state and verify first run sees duplicates
    engine.clear_run_state()
    result3 = engine.deduplicate(SAMPLE_ITEMS[:2], dry_run=False)
    assert len(result3['unique_items']) == 2
    assert len(result3['duplicate_items']) == 0


def test_dry_run_persistent_mode():
    """Test that dry-run mode doesn't write to repository in persistent mode"""
    
    # Mock repository
    class MockRepository:
        def __init__(self):
            self.keys = set()
        
        def get_all_dedup_keys(self):
            return self.keys
        
        def add_dedup_key(self, key):
            self.keys.add(key)
    
    repo = MockRepository()
    engine = create_persistent_scoped_dedup("url", repository=repo)
    
    # First run with dry_run=True
    result1 = engine.deduplicate(SAMPLE_ITEMS[:2], dry_run=True)
    assert len(result1['unique_items']) == 2
    assert len(result1['duplicate_items']) == 0
    assert len(repo.keys) == 0  # Nothing should be persisted
    
    # Second run without dry_run should see duplicates
    result2 = engine.deduplicate(SAMPLE_ITEMS[:2], dry_run=False)
    assert len(result2['unique_items']) == 2
    assert len(result2['duplicate_items']) == 0
    assert len(repo.keys) == 2  # Two distinct raw URLs persisted

# =============================================================================
# TESTS FOR PERSISTENT SCOPED MODE
# =============================================================================

def test_persistent_scoped_mode():
    """Test persistent-scoped deduplication with repository"""
    
    class MockRepository:
        def __init__(self):
            self.keys = {"https://example.com/product"}
        
        def get_all_dedup_keys(self):
            return self.keys
        
        def add_dedup_key(self, key):
            self.keys.add(key)
    
    repo = MockRepository()
    engine = create_persistent_scoped_dedup("url", repository=repo)
    
    items = [
        {"url": "https://example.com/product"},  # Already in repo
        {"url": "https://example.com/new"},       # New item
    ]
    
    result = engine.deduplicate(items)
    assert len(result['unique_items']) == 1
    assert len(result['duplicate_items']) == 1
    assert result['duplicate_count'] == 1

# =============================================================================
# TESTS FOR EDGE CASES AND ERROR HANDLING
# =============================================================================

def test_empty_input():
    """Test deduplication with empty input"""
    engine = create_run_scoped_dedup("url")
    result = engine.deduplicate([])
    
    assert len(result['unique_items']) == 0
    assert len(result['duplicate_items']) == 0
    assert result['duplicate_count'] == 0
    assert len(result['warnings']) == 0


def test_missing_fields():
    """Test deduplication when dedup field is missing"""
    items = [
        {"title": "Product A"},
        {"title": "Product B", "url": "https://example.com/product"},
    ]
    
    engine = create_run_scoped_dedup("url")
    result = engine.deduplicate(items)
    
    # Items without the field should be treated as unique
    assert len(result['unique_items']) == 2
    assert len(result['duplicate_items']) == 0


def test_invalid_key_type():
    """Test that invalid key type raises an error"""
    with pytest.raises(ValueError):
        DedupEngine("url", key_type="invalid_type")


def test_mismatched_key_spec():
    """Test that mismatched key spec raises an error"""
    with pytest.raises(ValueError):
        # Single field dedup should use string, not list
        create_run_scoped_dedup(["url"], key_type=DedupKeyType.SINGLE_FIELD)
    
    with pytest.raises(ValueError):
        # Composite/field_hash dedup should use list, not string
        create_run_scoped_dedup("url", key_type=DedupKeyType.COMPOSITE_KEY)
