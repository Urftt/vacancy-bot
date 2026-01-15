"""
Greenhouse ATS scraper.

LEARNING NOTE: What is an ATS?
------------------------------
ATS = Applicant Tracking System. It's software companies use to:
- Post job listings
- Accept applications
- Track candidates through the hiring process

Greenhouse is one of the most popular ATS platforms. The great news is
they provide a PUBLIC API for job boards - no authentication needed!

API Documentation: https://developers.greenhouse.io/job-board.html

LEARNING NOTE: Why API > HTML Scraping
--------------------------------------
Using an API instead of scraping HTML is better because:
1. STRUCTURED DATA: JSON with consistent field names vs messy HTML
2. STABILITY: APIs have versioning, HTML can change anytime
3. SPEED: One request gets all data vs multiple page loads
4. LEGALITY: Public API = explicit permission to access
5. NO BLOCKING: APIs don't have anti-bot measures

Always prefer APIs when available. Save HTML scraping for sites without APIs.
"""

import logging
from datetime import datetime
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ..models import Company, Job, Location
from .base import BaseScraper

logger = logging.getLogger(__name__)


class GreenhouseScraper(BaseScraper):
    """
    Scraper for companies using Greenhouse ATS.

    LEARNING NOTE: How Greenhouse URLs Work
    ---------------------------------------
    Greenhouse provides two API endpoints:

    1. List all jobs:
       GET https://boards-api.greenhouse.io/v1/boards/{board_id}/jobs

    2. Get job details:
       GET https://boards-api.greenhouse.io/v1/boards/{board_id}/jobs/{job_id}

    The board_id is the company's identifier, usually their name:
    - adyen, stripe, databricks, optiver, etc.

    The list endpoint returns basic info. For full details, you'd call
    the second endpoint for each job. We use the list endpoint since
    it has everything we need (title, location, URL).
    """

    # Base URL for the Greenhouse Job Board API
    API_BASE = "https://boards-api.greenhouse.io/v1/boards"

    @property
    def api_url(self) -> str:
        """Build the API URL for this company's job board."""
        return f"{self.API_BASE}/{self.company.board_id}/jobs"

    @retry(
        retry=retry_if_exception_type((
            httpx.TimeoutException,
            httpx.NetworkError,
        )),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
    )
    async def fetch_jobs(self) -> list[Job]:
        """
        Fetch all jobs from Greenhouse API.

        LEARNING NOTE: The @retry Decorator
        -----------------------------------
        This decorator from 'tenacity' automatically retries the function
        if certain exceptions occur. Here's what our config means:

        - retry_if_exception_type: Only retry on network/timeout errors
          (NOT on 404 or other HTTP errors that won't improve with retry)

        - stop_after_attempt(3): Give up after 3 tries

        - wait_exponential: Wait 2, 4, 8... seconds between retries
          This is polite - if the server is struggling, we back off

        Returns:
            List of Job objects parsed from API response
        """
        logger.debug(f"Fetching jobs from {self.api_url}")

        # Make the HTTP GET request
        # LEARNING: httpx.AsyncClient.get() is async - we await the response
        response = await self.client.get(
            self.api_url,
            timeout=self.config.scraping.request_timeout,
        )

        # Check for HTTP errors (4xx, 5xx status codes)
        # LEARNING: raise_for_status() throws httpx.HTTPStatusError if not 2xx
        response.raise_for_status()

        # Parse JSON response
        # LEARNING: Greenhouse returns {"jobs": [...], "meta": {...}}
        data = response.json()

        # Extract jobs array from response
        jobs_data = data.get("jobs", [])
        logger.debug(f"Greenhouse API returned {len(jobs_data)} jobs")

        # Convert each raw job dict to a Job object
        jobs = []
        for job_data in jobs_data:
            try:
                job = self._parse_job(job_data)
                jobs.append(job)
            except Exception as e:
                # Log but don't fail - one bad job shouldn't stop everything
                logger.warning(
                    f"Failed to parse job {job_data.get('id', 'unknown')}: {e}"
                )

        return jobs

    def _parse_job(self, data: dict[str, Any]) -> Job:
        """
        Parse a single job from Greenhouse API response.

        LEARNING NOTE: API Response Structure
        -------------------------------------
        Greenhouse returns jobs like this:

        {
            "id": 4012345,
            "title": "Senior Data Scientist",
            "updated_at": "2024-01-15T12:00:00Z",
            "absolute_url": "https://boards.greenhouse.io/company/jobs/4012345",
            "location": {
                "name": "Amsterdam, Netherlands"
            },
            "departments": [
                {"id": 123, "name": "Data Science"}
            ],
            "offices": [
                {"id": 456, "name": "Amsterdam", "location": "Netherlands"}
            ]
        }

        We extract what we need and normalize it into our Job model.

        Args:
            data: Raw job dict from Greenhouse API

        Returns:
            Parsed Job object
        """
        # Extract location - can be nested object or string
        location_data = data.get("location", {})
        if isinstance(location_data, dict):
            location_raw = location_data.get("name", "Unknown")
        else:
            location_raw = str(location_data) if location_data else "Unknown"

        # Parse location into structured data
        location = Location.from_raw(location_raw)

        # Extract department from departments array
        departments = data.get("departments", [])
        department = departments[0]["name"] if departments else None

        # Parse posting date
        # LEARNING: Greenhouse uses ISO 8601 format with timezone
        # We parse it, but handle missing/invalid dates gracefully
        posted_at = None
        if updated_at := data.get("updated_at"):
            try:
                # Handle ISO format: "2024-01-15T12:00:00Z"
                posted_at = datetime.fromisoformat(
                    updated_at.replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                logger.debug(f"Could not parse date: {updated_at}")

        return Job(
            external_id=str(data["id"]),
            company=self.company.name,
            title=data["title"],
            url=data["absolute_url"],
            location=location,
            department=department,
            posted_at=posted_at,
        )


# Example of what a Greenhouse API response looks like (for reference):
"""
{
    "jobs": [
        {
            "id": 4012345,
            "internal_job_id": 789012,
            "title": "Senior Data Scientist",
            "updated_at": "2024-01-15T12:00:00-07:00",
            "requisition_id": "DS-2024-001",
            "absolute_url": "https://boards.greenhouse.io/stripe/jobs/4012345",
            "location": {
                "name": "Amsterdam, Netherlands"
            },
            "metadata": null,
            "departments": [
                {
                    "id": 123,
                    "name": "Data Science & Analytics"
                }
            ],
            "offices": [
                {
                    "id": 456,
                    "name": "Amsterdam",
                    "location": "Amsterdam, Netherlands"
                }
            ]
        },
        ...
    ],
    "meta": {
        "total": 150
    }
}
"""
