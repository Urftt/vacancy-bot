"""
Scrapers package - handles fetching jobs from various career page APIs.

LEARNING NOTE: The Scraper Registry Pattern
-------------------------------------------
Instead of hardcoding which scraper to use for each company, we use a
"registry" - a dict mapping scraper types to their classes. This lets us:

1. Add new scrapers without modifying existing code
2. Dynamically select scrapers based on config
3. Keep the main code clean and simple

Usage:
    from vacancy_bot.scrapers import get_scraper

    scraper = get_scraper(company, http_client, config)
    jobs = await scraper.scrape()
"""

from typing import TYPE_CHECKING

import httpx

from ..models import Company, ScraperType
from .base import BaseScraper
from .greenhouse import GreenhouseScraper

if TYPE_CHECKING:
    from ..config import Config

# Registry mapping scraper types to their implementing classes
# LEARNING: This is a simple form of the "Strategy" design pattern
SCRAPER_REGISTRY: dict[ScraperType, type[BaseScraper]] = {
    ScraperType.GREENHOUSE: GreenhouseScraper,
    # Future scrapers will be added here:
    # ScraperType.SMARTRECRUITERS: SmartRecruitersScraper,
    # ScraperType.CUSTOM: CustomScraper,
}


def get_scraper(
    company: Company,
    client: httpx.AsyncClient,
    config: "Config",
) -> BaseScraper:
    """
    Factory function to create the appropriate scraper for a company.

    LEARNING NOTE: Factory Pattern
    ------------------------------
    A factory is a function (or class) that creates objects. Instead of:

        if company.scraper_type == "greenhouse":
            scraper = GreenhouseScraper(...)
        elif company.scraper_type == "smartrecruiters":
            scraper = SmartRecruitersScraper(...)

    We use:
        scraper = get_scraper(company, client, config)

    Benefits:
    - Single place to handle scraper creation
    - Easy to add new scraper types
    - Encapsulates the creation logic

    Args:
        company: Company configuration
        client: Shared HTTP client (for connection pooling)
        config: Global configuration

    Returns:
        Appropriate scraper instance for the company

    Raises:
        ValueError: If scraper type is not supported
    """
    scraper_class = SCRAPER_REGISTRY.get(company.scraper_type)

    if scraper_class is None:
        raise ValueError(
            f"No scraper registered for type '{company.scraper_type}'. "
            f"Available types: {list(SCRAPER_REGISTRY.keys())}"
        )

    return scraper_class(company=company, client=client, config=config)


# Export public API
__all__ = [
    "BaseScraper",
    "GreenhouseScraper",
    "get_scraper",
    "SCRAPER_REGISTRY",
]
