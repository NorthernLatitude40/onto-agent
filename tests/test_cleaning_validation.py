"""
Tests for cleaning and validation module
=========================================

Tests cover:
1. Field-level cleaning (trim, whitespace collapse, number/price extraction,
   URL normalization, HTML entity decoding, type conversion)
2. Record-level validation (required fields, format rules, failure strategies)
3. Integration with books.toscrape-style data (price/availability cleaning)
4. Missing field handling and warning preservation
"""
import pytest
from src.scraper.cleaning_validation import (
    FieldCleaningRule,
    MultiFieldCleaningRule,
    ValidationRule,
    CleaningStrategy,
    ValidationStrategy,
    clean_and_validate_items,
    clean_field_value
)

# =============================================================================
# TEST DATA
# =============================================================================

BOOKS_TOSCRAPE_SAMPLE = [
    {
        "title": "   The Great Gatsby   ",
        "price": "£25.10",
        "availability": "In stock (3 available)",
        "description": "\u0026quot;Some book description\u0026quot;",
        "url": "  https://books.toscrape.com/index.php?pages=2&sort=price&ref=special  ",
    },
    {
        "title": "   To Kill a Mockingbird   ",
        "price": "£15.99",
        "availability": "In stock (5 available)",
        "description": "Another book",
        "url": "https://books.toscrape.com/book.php?id=2",
    },
    {
        "title": "   1984   ",
        "price": "£10.50",
        "availability": "Out of stock",
        "description": "Dystopian novel",
        "url": "https://books.toscrape.com/book.php?id=3&sort=title",
    },
]

# =============================================================================
# FIELD-LEVEL CLEANING TESTS
# =============================================================================

class TestFieldCleaning:
    """Test field-level cleaning operations"""
    
    def test_trim_strategy(self):
        """Test TRIM strategy removes leading/trailing whitespace"""
        value, warnings = clean_field_value("  hello world  ", CleaningStrategy.TRIM)
        assert value == "hello world"
        assert warnings == []
    
    def test_trim_empty_string(self):
        """Test TRIM strategy handles empty strings"""
        value, warnings = clean_field_value("", CleaningStrategy.TRIM)
        assert value is None
        assert warnings == []
    
    def test_collapse_whitespace_strategy(self):
        """Test COLLAPSE_WHITESPACE strategy"""
        value, warnings = clean_field_value("hello   world\t\n  test", CleaningStrategy.COLLAPSE_WHITESPACE)
        assert value == "hello world test"
        assert warnings == []
    
    def test_extract_number_strategy(self):
        """Test EXTRACT_NUMBER strategy"""
        # Extract from string
        value, warnings = clean_field_value("Price: $12.99", CleaningStrategy.EXTRACT_NUMBER)
        assert value == 12.99
        
        # Extract negative number
        value, warnings = clean_field_value("-42.5", CleaningStrategy.EXTRACT_NUMBER)
        assert value == -42.5
    
    def test_extract_price_strategy(self):
        """Test EXTRACT_PRICE strategy handles various formats"""
        # UK pounds format
        value, warnings = clean_field_value("£25.10", CleaningStrategy.EXTRACT_PRICE)
        assert value == 25.10
        
        # European format with comma
        value, warnings = clean_field_value("12,99 €", CleaningStrategy.EXTRACT_PRICE)
        assert value == 12.99
    
    def test_normalize_url_strategy(self):
        """Test NORMALIZE_URL strategy"""
        # Add https:// if missing
        value, warnings = clean_field_value("books.toscrape.com/path", CleaningStrategy.NORMALIZE_URL)
        assert value == "https://books.toscrape.com/path"
        
        # Sort query parameters
        url = "https://example.com?b=2&a=1&c=3"
        value, warnings = clean_field_value(url, CleaningStrategy.NORMALIZE_URL)
        assert "a=1" in value and "b=2" in value and "c=3" in value
    
    def test_decode_html_strategy(self):
        """Test DECODE_HTML strategy"""
        value, warnings = clean_field_value("\u0026quot;Hello\u0026quot;", CleaningStrategy.DECODE_HTML)
        assert value == '"Hello"'
    
    def test_type_conversion_strategy(self):
        """Test TYPE_CONVERSION strategy"""
        # Convert to int
        value, warnings = clean_field_value("42", CleaningStrategy.TYPE_CONVERSION, {"target_type": "int"})
        assert value == 42
        
        # Convert to float
        value, warnings = clean_field_value("3.14", CleaningStrategy.TYPE_CONVERSION, {"target_type": "float"})
        assert value == 3.14
        
        # Convert to bool
        value, warnings = clean_field_value("yes", CleaningStrategy.TYPE_CONVERSION, {"target_type": "bool"})
        assert value is True
    
    def test_unknown_strategy(self):
        """Test unknown strategy returns original value with warning"""
        value, warnings = clean_field_value("test", "unknown_strategy")
        assert value == "test"
        assert len(warnings) > 0

# =============================================================================
# RECORD-LEVEL VALIDATION TESTS
# =============================================================================

class TestRecordValidation:
    """Test record-level validation operations"""
    
    def test_required_field_validation(self):
        """Test required field validation"""
        rule = ValidationRule(
            field_validations=[{"field": "title", "required": True}],
            failure_strategy=ValidationStrategy.DROP_ITEM
        )
        
        # Valid record
        result = clean_and_validate_items([{"title": "Book 1"}], validation_rule=rule)
        assert len(result["valid_items"]) == 1
        
        # Missing required field
        result = clean_and_validate_items([{}], validation_rule=rule)
        assert len(result["rejected_items"]) == 1
    
    def test_regex_format_validation(self):
        """Test regex-based format validation"""
        rule = ValidationRule(
            format_rules=[{
                "field": "price",
                "type": "regex",
                "pattern": r'^\d+\.\d{2}$',
                "error_msg": "Price must be in format XX.XX"
            }],
            failure_strategy=ValidationStrategy.DROP_ITEM
        )
        
        # Valid price
        result = clean_and_validate_items([{"price": "15.99"}], validation_rule=rule)
        assert len(result["valid_items"]) == 1
        
        # Invalid price
        result = clean_and_validate_items([{"price": "15,99"}], validation_rule=rule)
        assert len(result["rejected_items"]) == 1
    
    def test_number_range_validation(self):
        """Test number range validation"""
        rule = ValidationRule(
            format_rules=[{
                "field": "price",
                "type": "number_range",
                "min": 0,
                "max": 100,
                "error_msg": "Price must be between 0 and 100"
            }],
            failure_strategy=ValidationStrategy.DROP_ITEM
        )
        
        # Valid price
        result = clean_and_validate_items([{"price": 50.0}], validation_rule=rule)
        assert len(result["valid_items"]) == 1
        
        # Price too high
        result = clean_and_validate_items([{"price": 150.0}], validation_rule=rule)
        assert len(result["rejected_items"]) == 1
    
    def test_failure_strategy_drop_item(self):
        """Test DROP_ITEM failure strategy"""
        rule = ValidationRule(
            field_validations=[{"field": "title", "required": True}],
            failure_strategy=ValidationStrategy.DROP_ITEM
        )
        
        result = clean_and_validate_items([{"title": "Book 1"}, {}], validation_rule=rule)
        assert len(result["valid_items"]) == 1
        assert len(result["rejected_items"]) == 1
    
    def test_failure_strategy_keep_with_warnings(self):
        """Test KEEP_WITH_WARNINGS failure strategy"""
        rule = ValidationRule(
            field_validations=[{"field": "title", "required": True}],
            failure_strategy=ValidationStrategy.KEEP_WITH_WARNINGS
        )
        
        result = clean_and_validate_items([{"title": "Book 1"}, {}], validation_rule=rule)
        assert len(result["valid_items"]) == 2
        # Second item should have warnings
        assert "_validation_warnings" in result["valid_items"][1]
    
    def test_failure_strategy_fail_step(self):
        """Test FAIL_STEP failure strategy (rejects invalid items)"""
        rule = ValidationRule(
            field_validations=[{"field": "title", "required": True}],
            failure_strategy=ValidationStrategy.FAIL_STEP
        )
        
        result = clean_and_validate_items([{"title": "Book 1"}, {}], validation_rule=rule)
        assert len(result["valid_items"]) == 1
        assert len(result["rejected_items"]) == 1

# =============================================================================
# INTEGRATION TESTS (books.toscrape style)
# =============================================================================

class TestBooksToscrapeIntegration:
    """Test integration with books.toscrape-style data"""
    
    def test_price_and_availability_cleaning(self):
        """Test cleaning of price and availability fields"""
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("title", CleaningStrategy.COLLAPSE_WHITESPACE),
            FieldCleaningRule("price", CleaningStrategy.EXTRACT_PRICE),
            FieldCleaningRule("availability", CleaningStrategy.COLLAPSE_WHITESPACE),
        ])
        
        result = clean_and_validate_items(BOOKS_TOSCRAPE_SAMPLE, cleaning_rules)
        assert len(result["valid_items"]) == 3
        
        # Check price extraction
        assert result["valid_items"][0]["price"] == 25.10
        assert result["valid_items"][1]["price"] == 15.99
        assert result["valid_items"][2]["price"] == 10.50
    
    def test_url_normalization(self):
        """Test URL normalization for books.toscrape"""
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("url", CleaningStrategy.NORMALIZE_URL),
        ])
        
        result = clean_and_validate_items(BOOKS_TOSCRAPE_SAMPLE, cleaning_rules)
        assert len(result["valid_items"]) == 3
        
        # URLs should be normalized (https:// added, query params sorted)
        for item in result["valid_items"]:
            assert item["url"].startswith("https://")
    
    def test_html_entity_decoding(self):
        """Test HTML entity decoding for descriptions"""
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("description", CleaningStrategy.DECODE_HTML),
        ])
        
        result = clean_and_validate_items(BOOKS_TOSCRAPE_SAMPLE, cleaning_rules)
        assert len(result["valid_items"]) == 3
        
        # First item's description should have decoded quotes
        assert result["valid_items"][0]["description"] == '"Some book description"'
    
    def test_missing_field_handling(self):
        """Test handling of missing fields with required flag"""
        # Create items with missing availability field
        incomplete_books = [
            {"title": "Book 1", "price": "£10.00"},
            {"title": "Book 2", "price": "£20.00", "availability": "In stock"},
        ]
        
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("title", CleaningStrategy.COLLAPSE_WHITESPACE),
            FieldCleaningRule("price", CleaningStrategy.EXTRACT_PRICE, required=True),
            FieldCleaningRule("availability", CleaningStrategy.COLLAPSE_WHITESPACE, required=False),
        ])
        
        result = clean_and_validate_items(incomplete_books, cleaning_rules)
        assert len(result["valid_items"]) == 2
        # Both should be valid since price is present and availability is not required
    
    def test_warning_preservation(self):
        """Test that warnings are preserved in results"""
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("title", CleaningStrategy.COLLAPSE_WHITESPACE),
            # This will generate a warning for invalid URL
            FieldCleaningRule("url", CleaningStrategy.NORMALIZE_URL),
        ])
        
        # Add an item with potentially problematic URL that will fail normalization
        test_items = [
            {"title": "Book 1", "url": "http://[invalid]"},  # Invalid IP address
        ]
        
        result = clean_and_validate_items(test_items, cleaning_rules)
        assert len(result["valid_items"]) == 1
        # Should have warnings about URL normalization
        assert len(result["warnings"]) > 0

# =============================================================================
# COMPLETE PIPELINE TESTS
# =============================================================================

class TestCompletePipeline:
    """Test complete cleaning and validation pipeline"""
    
    def test_end_to_end_pipeline(self):
        """Test complete pipeline with both cleaning and validation"""
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("title", CleaningStrategy.COLLAPSE_WHITESPACE),
            FieldCleaningRule("price", CleaningStrategy.EXTRACT_PRICE, required=True),
            FieldCleaningRule("availability", CleaningStrategy.COLLAPSE_WHITESPACE),
        ])
        
        validation_rule = ValidationRule(
            field_validations=[
                {"field": "title", "required": True},
                {"field": "price", "required": True, "allow_empty": False}
            ],
            format_rules=[{
                "field": "price",
                "type": "number_range",
                "min": 0,
                "max": 1000,
                "error_msg": "Price must be reasonable"
            }],
            failure_strategy=ValidationStrategy.KEEP_WITH_WARNINGS
        )
        
        # Mix of valid and invalid items
        test_data = [
            {"title": "   Good Book   ", "price": "£25.10", "availability": "In stock"},
            {"title": "   Bad Book   ", "price": "£5000.00", "availability": "Out of stock"},  # Price too high
            {"title": "   Missing Price   ", "availability": "In stock"},  # Missing price
        ]
        
        result = clean_and_validate_items(test_data, cleaning_rules, validation_rule)
        assert len(result["valid_items"]) == 3  # All kept with warnings due to strategy
        assert len(result["rejected_items"]) == 0
        
        # Check that prices were extracted correctly
        assert result["valid_items"][0]["price"] == 25.10
        assert result["valid_items"][1]["price"] == 5000.00
        assert "_validation_warnings" in result["valid_items"][1]  # Should have warnings about price
    
    def test_empty_input(self):
        """Test that empty input returns empty results"""
        result = clean_and_validate_items([], None, None)
        assert len(result["valid_items"]) == 0
        assert len(result["rejected_items"]) == 0
        assert len(result["warnings"]) == 0
    
    def test_serialization_deserialization(self):
        """Test that rules can be serialized and deserialized"""
        rule = FieldCleaningRule("title", CleaningStrategy.TRIM, {"max_length": 100}, True)
        rule_dict = rule.to_dict()
        
        reconstructed = FieldCleaningRule.from_dict(rule_dict)
        assert reconstructed.field_name == "title"
        assert reconstructed.strategy == CleaningStrategy.TRIM
        assert reconstructed.params["max_length"] == 100
        assert reconstructed.required is True

# =============================================================================
# EDGE CASE TESTS
# =============================================================================

class TestEdgeCases:
    """Test edge cases and error conditions"""
    
    def test_none_values(self):
        """Test handling of None values"""
        result = clean_and_validate_items([{"field": None}], None)
        assert len(result["valid_items"]) == 1
        assert result["valid_items"][0]["field"] is None
    
    def test_mixed_types(self):
        """Test handling of mixed data types"""
        items = [
            {"value": "42"},
            {"value": 42},
            {"value": 42.5},
        ]
        
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("value", CleaningStrategy.TYPE_CONVERSION, {"target_type": "float"}),
        ])
        
        result = clean_and_validate_items(items, cleaning_rules)
        assert len(result["valid_items"]) == 3
        for item in result["valid_items"]:
            assert isinstance(item["value"], float)
    
    def test_special_characters(self):
        """Test handling of special characters and Unicode"""
        items = [
            {"text": "Hello 世界 🌍"},
            {"text": "Test\twith\ttabs"},
        ]
        
        cleaning_rules = MultiFieldCleaningRule([
            FieldCleaningRule("text", CleaningStrategy.COLLAPSE_WHITESPACE),
        ])
        
        result = clean_and_validate_items(items, cleaning_rules)
        assert len(result["valid_items"]) == 2
        assert "Hello 世界 🌍" in result["valid_items"][0]["text"]
