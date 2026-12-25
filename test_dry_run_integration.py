"""
Integration test for dry-run pipeline functionality
"""
import asyncio
from unittest.mock import patch
from src.service.scraper_service import ScraperService


async def _run_dry_run_pipeline():
    scraper_service = ScraperService()
    fake_config = {
        "target_url": "https://books.toscrape.com/",
        "headers": {},
        "timeout": 10,
        "scraper_type": "html",
        "steps": [],
    }

    with patch.object(scraper_service, "_load_scraper_config", return_value=fake_config):
        result = await scraper_service.execute_scrape(
            config_id=1,
            run_id=None,
            dry_run=True,
            parsing_rules=[
                {
                    "css_selector": ".product_pod",
                    "mappings": [
                        {"source_key": "h3 a", "target_field": "title"},
                        {"source_key": ".price_color", "target_field": "price"},
                    ],
                }
            ],
        )

    assert "pipeline_stats" in result
    assert "valid_count" in result["pipeline_stats"]
    assert "rejected_count" in result["pipeline_stats"]
    assert "duplicate_count" in result["pipeline_stats"]


def test_dry_run_pipeline():
    asyncio.run(_run_dry_run_pipeline())
