"""
Base scraper class - abstract interface for all scrapers.

LEARNING NOTE: Abstract Base Classes (ABC)
------------------------------------------
An ABC defines a "contract" that all subclasses must follow. It:
1. Declares abstract methods that MUST be implemented
2. Provides concrete methods that CAN be shared
3. Cannot be instantiated directly (you must subclass)

This ensures all scrapers have a consistent interface while allowing
different implementations for Greenhouse, SmartRecruiters, etc.

The pattern here is called "Template Method":
- scrape() is the template - it defines the algorithm structure
- fetch_jobs() is abstract - subclasses provide the implementation
- filter_jobs() is concrete - shared by all subclasses
"""

import asyncio
import logging
from abc import ABC, abstractmethod
from time import perf_counter
from typing import TYPE_CHECKING

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ..models import Company, Job, ScrapeResult

if TYPE_CHECKING:
    from ..config import Config

logger = logging.getLogger(__name__)


class BaseScraper(ABC):
    """
    Abstract base class for all job scrapers.

    LEARNING NOTE: Why share an HTTP client?
    ----------------------------------------
    Creating a new httpx.AsyncClient for each request is wasteful because:
    1. Each client creates new TCP connections
    2. Connections take time to establish (handshake)
    3. We lose HTTP/2 multiplexing benefits

    By sharing one client across all scrapers:
    - Connections are reused (connection pooling)
    - Multiple requests can share one connection (HTTP/2)
    - We use fewer system resources

    This is why __init__ takes a client parameter rather than creating one.
    """

    def __init__(
        self,
        company: Company,
        client: httpx.AsyncClient,
        config: "Config",
    ) -> None:
        """
        Initialize the scraper.

        Args:
            company: Company configuration (name, board_id, etc.)
            client: Shared HTTP client for making requests
            config: Global configuration (filters, timeouts, etc.)
        """
        self.company = company
        self.client = client
        self.config = config

    @property
    def company_name(self) -> str:
        """Convenience property for the company name."""
        return self.company.name

    @abstractmethod
    async def fetch_jobs(self) -> list[Job]:
        """
        Fetch all jobs from the company's career page.

        This is the method each scraper must implement. It should:
        1. Make HTTP request(s) to the career page/API
        2. Parse the response into Job objects
        3. Return ALL jobs (filtering happens in filter_jobs)

        Returns:
            List of Job objects (unfiltered)

        Raises:
            httpx.HTTPError: If the request fails

        LEARNING NOTE: @abstractmethod
        ------------------------------
        This decorator marks the method as abstract, meaning:
        - BaseScraper cannot be instantiated directly
        - Any subclass MUST implement this method
        - If a subclass forgets, Python raises TypeError at class definition

        This is how we enforce that all scrapers provide fetch_jobs().
        """
        pass

    async def scrape(self) -> ScrapeResult:
        """
        Main entry point: fetch, filter, and return results.

        This is the "template method" - it defines the algorithm:
        1. Record start time
        2. Call fetch_jobs() (implemented by subclass)
        3. Call filter_jobs() (implemented here)
        4. Record end time and return result

        LEARNING NOTE: Template Method Pattern
        --------------------------------------
        The template method pattern lets us:
        - Define the skeleton of an algorithm in a base class
        - Let subclasses override specific steps
        - Ensure the overall structure is consistent

        Here, scrape() is the template. Subclasses only implement
        fetch_jobs() while we handle timing, filtering, and error handling.

        Returns:
            ScrapeResult with success status, job counts, and timing
        """
        start_time = perf_counter()

        try:
            logger.info(f"Scraping {self.company_name}...")

            # Fetch all jobs (subclass implementation)
            all_jobs = await self.fetch_jobs()
            logger.debug(f"{self.company_name}: fetched {len(all_jobs)} jobs")

            # Filter to matching jobs
            matched_jobs = self.filter_jobs(all_jobs)
            logger.info(
                f"{self.company_name}: {len(matched_jobs)}/{len(all_jobs)} jobs matched filters"
            )

            duration = perf_counter() - start_time
            return ScrapeResult(
                company=self.company_name,
                success=True,
                jobs_found=len(all_jobs),
                jobs_matched=len(matched_jobs),
                duration_seconds=round(duration, 2),
            )

        except Exception as e:
            duration = perf_counter() - start_time
            logger.error(f"{self.company_name}: scrape failed - {e}")
            return ScrapeResult(
                company=self.company_name,
                success=False,
                error_message=str(e),
                duration_seconds=round(duration, 2),
            )

    async def scrape_and_get_jobs(self) -> tuple[ScrapeResult, list[Job]]:
        """
        Fetch, filter, and return both the result summary AND the jobs.

        This is useful when you need the actual job data, not just counts.

        Returns:
            Tuple of (ScrapeResult, list of matched jobs)
        """
        start_time = perf_counter()

        try:
            logger.info(f"Scraping {self.company_name}...")

            all_jobs = await self.fetch_jobs()
            matched_jobs = self.filter_jobs(all_jobs)

            logger.info(
                f"{self.company_name}: {len(matched_jobs)}/{len(all_jobs)} jobs matched"
            )

            duration = perf_counter() - start_time
            result = ScrapeResult(
                company=self.company_name,
                success=True,
                jobs_found=len(all_jobs),
                jobs_matched=len(matched_jobs),
                duration_seconds=round(duration, 2),
            )
            return result, matched_jobs

        except Exception as e:
            duration = perf_counter() - start_time
            logger.error(f"{self.company_name}: scrape failed - {e}")
            result = ScrapeResult(
                company=self.company_name,
                success=False,
                error_message=str(e),
                duration_seconds=round(duration, 2),
            )
            return result, []

    def filter_jobs(self, jobs: list[Job]) -> list[Job]:
        """
        Filter jobs based on configured criteria.

        LEARNING NOTE: Filter chain
        ---------------------------
        We apply filters sequentially, each one narrowing the list:
        1. Title must match patterns (data scientist, ml engineer, etc.)
        2. Title must NOT match exclude patterns (intern, junior, etc.)
        3. Location must be Netherlands (if require_netherlands=True)
        4. Must not be remote (if exclude_remote=True)

        This is like a pipeline: jobs -> title filter -> exclude filter -> location filter -> result

        Args:
            jobs: List of Job objects to filter

        Returns:
            Filtered list of jobs matching all criteria
        """
        filters = self.config.filters
        filtered = jobs

        # Filter 1: Title must contain at least one wanted pattern
        filtered = [
            job for job in filtered
            if job.matches_title_pattern(filters.title_patterns)
        ]
        logger.debug(f"After title filter: {len(filtered)} jobs")

        # Filter 2: Title must NOT contain excluded patterns
        filtered = [
            job for job in filtered
            if not any(
                pattern.lower() in job.title.lower()
                for pattern in filters.exclude_patterns
            )
        ]
        logger.debug(f"After exclude filter: {len(filtered)} jobs")

        # Filter 3: Must be in Netherlands
        if filters.require_netherlands:
            filtered = [
                job for job in filtered
                if job.location.is_netherlands
            ]
            logger.debug(f"After Netherlands filter: {len(filtered)} jobs")

        # Filter 4: Exclude remote positions
        if filters.exclude_remote:
            filtered = [
                job for job in filtered
                if not job.location.is_remote
            ]
            logger.debug(f"After remote filter: {len(filtered)} jobs")

        return filtered


def with_retry(func):
    """
    Decorator to add retry logic with exponential backoff.

    LEARNING NOTE: Retry with Exponential Backoff
    ---------------------------------------------
    When making HTTP requests, things can fail temporarily:
    - Network hiccup
    - Server overloaded (429 Too Many Requests)
    - Timeout

    Instead of failing immediately, we retry with increasing delays:
    - Attempt 1: fail -> wait 2 seconds
    - Attempt 2: fail -> wait 4 seconds
    - Attempt 3: fail -> wait 8 seconds
    - Attempt 4: fail -> give up

    "Exponential" means the delay doubles each time.
    This is polite to servers - if they're overloaded, we back off.

    The tenacity library handles this elegantly with decorators.
    """
    return retry(
        # Retry on these specific exceptions
        retry=retry_if_exception_type((
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.HTTPStatusError,
        )),
        # Stop after 3 attempts
        stop=stop_after_attempt(3),
        # Wait 2^x seconds between retries (2, 4, 8...)
        wait=wait_exponential(multiplier=1, min=2, max=30),
        # Log retries
        before_sleep=lambda retry_state: logger.warning(
            f"Retry attempt {retry_state.attempt_number} after error: "
            f"{retry_state.outcome.exception() if retry_state.outcome else 'unknown'}"
        ),
    )(func)
