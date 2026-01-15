"""
Data models for the vacancy bot.

This module defines the core data structures using Pydantic, which provides:
1. Type validation - ensures data matches expected types
2. Serialization - easy conversion to/from JSON and dicts
3. Computed fields - derived values like content_hash

LEARNING NOTE: Pydantic vs dataclasses
--------------------------------------
Python's built-in dataclasses are simpler but don't validate data.
Pydantic adds runtime validation - if you try to create a Job with
title=123 instead of title="string", it will raise an error immediately.
This catches bugs early, especially when parsing external API responses.
"""

from datetime import datetime
from enum import Enum
import hashlib
from typing import Self

from pydantic import BaseModel, Field, computed_field, model_validator


class ScraperType(str, Enum):
    """
    Supported scraper types.

    LEARNING NOTE: Why str, Enum?
    -----------------------------
    Inheriting from both str and Enum lets us use these values directly
    in string contexts (like YAML config) while still having enum benefits
    like autocompletion and type checking.
    """
    GREENHOUSE = "greenhouse"
    SMARTRECRUITERS = "smartrecruiters"
    CUSTOM = "custom"


class Location(BaseModel):
    """
    Parsed and normalized location data.

    We store both the raw string from the API and parsed components
    so we can filter effectively while preserving original data.

    Example:
        raw: "Amsterdam, Netherlands"
        city: "Amsterdam"
        country: "Netherlands"
        is_remote: False
        is_netherlands: True
    """
    raw: str = Field(description="Original location string from source")
    city: str | None = Field(default=None, description="Extracted city name")
    country: str | None = Field(default=None, description="Extracted country name")
    is_remote: bool = Field(default=False, description="True if fully remote position")
    is_netherlands: bool = Field(default=False, description="True if location is in NL")

    @classmethod
    def from_raw(cls, raw: str) -> "Location":
        """
        Parse a raw location string into structured data.

        LEARNING NOTE: Location parsing is tricky!
        ------------------------------------------
        Companies format locations inconsistently:
        - "Amsterdam, Netherlands"
        - "Amsterdam, NL"
        - "Amsterdam" (assumes country)
        - "Remote - Netherlands"
        - "Hybrid (Amsterdam)"

        We use simple heuristics here. For production, you might use
        a library like 'geopy' or a location parsing API.
        """
        raw_lower = raw.lower()

        # Detect remote positions
        # LEARNING: We check for "remote" but also patterns like "work from anywhere"
        is_remote = any(pattern in raw_lower for pattern in [
            "remote",
            "work from home",
            "work from anywhere",
            "wfh",
        ])

        # Detect Netherlands
        # LEARNING: Companies use different spellings/abbreviations
        netherlands_patterns = [
            "netherlands",
            "nederland",
            "the netherlands",
            "amsterdam",
            "rotterdam",
            "utrecht",
            "the hague",
            "den haag",
            "eindhoven",
            ", nl",  # Comma+NL to avoid matching "only" etc.
        ]
        is_netherlands = any(pattern in raw_lower for pattern in netherlands_patterns)

        # Simple city/country extraction
        # LEARNING: This is a basic approach - split by comma and take parts
        parts = [p.strip() for p in raw.split(",")]
        city = parts[0] if parts else None
        country = parts[-1] if len(parts) > 1 else None

        return cls(
            raw=raw,
            city=city,
            country=country,
            is_remote=is_remote,
            is_netherlands=is_netherlands,
        )


class Job(BaseModel):
    """
    A job posting scraped from a company's career page.

    LEARNING NOTE: Why use content_hash?
    ------------------------------------
    We need to detect if we've seen a job before (deduplication).
    Options:
    1. URL alone - but URLs might change format
    2. external_id alone - but different companies might reuse IDs
    3. Content hash - hash of key fields, reliable across changes

    We use SHA256 hash of external_id + company + title + url.
    Even if a job is reposted with a new URL, we'll catch duplicates
    by the external_id + company combination.
    """
    external_id: str = Field(description="Job ID from the source system (e.g., Greenhouse ID)")
    company: str = Field(description="Company name")
    title: str = Field(description="Job title")
    url: str = Field(description="Direct link to the job posting")
    location: Location = Field(description="Parsed location data")
    department: str | None = Field(default=None, description="Department or team name")
    posted_at: datetime | None = Field(default=None, description="When the job was posted")
    scraped_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="When we scraped this job"
    )

    @computed_field
    @property
    def content_hash(self) -> str:
        """
        Generate a hash for deduplication.

        LEARNING NOTE: computed_field
        -----------------------------
        This is a Pydantic feature that creates a field from a method.
        The value isn't stored, it's computed on access. This means:
        - It's always up-to-date if underlying fields change
        - It's included when serializing to dict/JSON
        - It's read-only (can't be set directly)

        We use SHA256 and take first 16 chars for a reasonably unique,
        compact identifier. Full SHA256 is 64 chars which is overkill.
        """
        # Create a deterministic string from key identifying fields
        content = f"{self.external_id}|{self.company}|{self.title}|{self.url}"
        # Hash it and take first 16 characters
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def matches_title_pattern(self, patterns: list[str]) -> bool:
        """
        Check if job title matches any of the given patterns.

        Args:
            patterns: List of lowercase patterns like ["data scientist", "ml engineer"]

        Returns:
            True if title contains any pattern (case-insensitive)

        LEARNING NOTE: Simple string matching vs regex
        ----------------------------------------------
        For job titles, simple substring matching works well because:
        - Titles are short and structured
        - We want "Senior Data Scientist" to match "data scientist"
        - Regex would be overkill and harder to configure

        If you needed more complex matching (e.g., "3+ years experience"),
        you'd use regex: re.search(pattern, self.title, re.IGNORECASE)
        """
        title_lower = self.title.lower()
        return any(pattern.lower() in title_lower for pattern in patterns)


class Company(BaseModel):
    """
    Configuration for a company to scrape.

    This is loaded from the YAML config file and tells the scraper:
    - Which company this is
    - What scraper type to use (greenhouse, smartrecruiters, etc.)
    - The board_id or URL needed to fetch jobs
    """
    name: str = Field(description="Company display name")
    scraper_type: ScraperType = Field(description="Which scraper to use")
    board_id: str = Field(description="Board identifier (e.g., 'stripe' for Greenhouse)")
    enabled: bool = Field(default=True, description="Whether to scrape this company")

    # Optional overrides for custom scrapers
    base_url: str | None = Field(
        default=None,
        description="Custom URL override (for non-standard setups)"
    )


class ScrapeResult(BaseModel):
    """
    Result of scraping a single company.

    We track success/failure and counts so the main loop can:
    - Log what happened
    - Continue on failures (graceful degradation)
    - Report summary statistics
    """
    company: str
    success: bool
    jobs_found: int = Field(default=0, description="Total jobs returned by API")
    jobs_matched: int = Field(default=0, description="Jobs matching our filters")
    error_message: str | None = Field(default=None, description="Error details if failed")
    duration_seconds: float = Field(default=0.0, description="How long the scrape took")

    @model_validator(mode="after")
    def validate_error_on_failure(self) -> Self:
        """
        Ensure we have an error message when success=False.

        LEARNING NOTE: model_validator
        ------------------------------
        This runs after the model is created and can validate
        relationships between fields. Here we ensure consistency:
        if success=False, there should be an error_message.
        """
        if not self.success and not self.error_message:
            self.error_message = "Unknown error"
        return self
