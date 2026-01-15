"""
Configuration loading and validation.

This module handles loading settings from YAML files and environment variables.
Configuration is validated using Pydantic to catch errors early.

LEARNING NOTE: Why YAML for config?
-----------------------------------
YAML is human-readable and supports comments, making it ideal for config files.
Compared to JSON:
- YAML allows comments (# this is a comment)
- YAML doesn't require quotes around strings
- YAML supports multi-line strings easily

Compared to .env files:
- YAML supports nested structures (filters.title_patterns)
- YAML supports lists directly
- .env is better for secrets (we use env vars for those)
"""

import os
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from .models import Company


class FilterConfig(BaseModel):
    """
    Configuration for job filtering.

    Defines which jobs to include/exclude based on title, location, etc.
    """
    title_patterns: list[str] = Field(
        default=[
            "data scientist",
            "machine learning",
            "ml engineer",
            "applied scientist",
            "mlops",
        ],
        description="Job titles must contain one of these patterns (case-insensitive)"
    )

    exclude_remote: bool = Field(
        default=True,
        description="Exclude fully remote positions"
    )

    exclude_patterns: list[str] = Field(
        default=["intern", "junior", "student"],
        description="Exclude jobs with these patterns in title (case-insensitive)"
    )

    require_netherlands: bool = Field(
        default=True,
        description="Only include jobs in the Netherlands"
    )


class ScrapingConfig(BaseModel):
    """
    Configuration for the scraping behavior.

    LEARNING NOTE: Rate limiting
    ----------------------------
    Being a good citizen when scraping means:
    1. Not hammering servers with too many requests
    2. Using reasonable timeouts
    3. Identifying yourself via User-Agent

    Even though we're using public APIs, it's polite to add delays
    and limit concurrent requests.
    """
    request_timeout: int = Field(
        default=30,
        description="Timeout in seconds for each HTTP request"
    )

    delay_between_requests: float = Field(
        default=1.0,
        description="Seconds to wait between requests to same host"
    )

    max_retries: int = Field(
        default=3,
        description="Maximum retry attempts for failed requests"
    )

    user_agent: str = Field(
        default="VacancyBot/0.1 (personal job search; github.com/vacancy-bot)",
        description="User-Agent header for HTTP requests"
    )


class LoggingConfig(BaseModel):
    """Logging configuration."""
    level: str = Field(
        default="INFO",
        description="Log level: DEBUG, INFO, WARNING, ERROR"
    )

    log_file: str | None = Field(
        default="logs/vacancy_bot.log",
        description="Path to log file (None for console only)"
    )


class Config(BaseModel):
    """
    Root configuration model.

    This is the main config class that loads from config.yaml.
    All fields have sensible defaults so a minimal config file works.

    LEARNING NOTE: Configuration hierarchy
    --------------------------------------
    We support multiple config sources with this priority:
    1. Environment variables (for secrets like EMAIL_PASSWORD)
    2. config.yaml file (for most settings)
    3. Default values (defined here in the model)

    This pattern lets you:
    - Keep secrets out of config files
    - Override settings per environment
    - Have working defaults for quick setup
    """
    filters: FilterConfig = Field(default_factory=FilterConfig)
    scraping: ScrapingConfig = Field(default_factory=ScrapingConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    companies: list[Company] = Field(default_factory=list)

    # Paths
    data_dir: str = Field(default="data", description="Directory for database and data files")

    @field_validator("companies", mode="before")
    @classmethod
    def parse_companies(cls, v: list[dict] | list[Company]) -> list[Company]:
        """
        Parse company configs from dicts.

        LEARNING NOTE: field_validator with mode="before"
        ------------------------------------------------
        This runs BEFORE Pydantic's normal parsing. It lets us
        transform the raw YAML data into proper Company objects.

        The 'mode="before"' means we get the raw input (dicts from YAML),
        while 'mode="after"' would give us already-parsed Company objects.
        """
        if not v:
            return []
        return [
            Company(**item) if isinstance(item, dict) else item
            for item in v
        ]

    @classmethod
    def load(cls, config_path: Path | str = "config.yaml") -> "Config":
        """
        Load configuration from a YAML file.

        Args:
            config_path: Path to the config file

        Returns:
            Validated Config object

        Raises:
            FileNotFoundError: If config file doesn't exist
            ValidationError: If config is invalid

        LEARNING NOTE: The loading process
        ----------------------------------
        1. Read the YAML file as a Python dict
        2. Expand environment variables (${VAR} syntax)
        3. Pass to Pydantic for validation
        4. Return typed Config object

        This gives us type-safe access to all settings.
        """
        config_path = Path(config_path)

        if not config_path.exists():
            # Return default config if no file exists
            # This allows running with just defaults for testing
            return cls()

        with open(config_path) as f:
            raw_config = yaml.safe_load(f) or {}

        # Expand environment variables in string values
        raw_config = cls._expand_env_vars(raw_config)

        return cls.model_validate(raw_config)

    @classmethod
    def _expand_env_vars(cls, obj: dict | list | str | any) -> any:
        """
        Recursively expand ${VAR} patterns with environment variable values.

        LEARNING NOTE: Environment variable expansion
        ---------------------------------------------
        This lets you write in config.yaml:
            password: ${MY_SECRET_PASSWORD}

        And the value will be pulled from the environment variable.
        This is crucial for:
        - Keeping secrets out of config files
        - Different settings per environment (dev/prod)
        - Docker/container deployments where env vars are standard

        The regex r'\\$\\{([^}]+)\\}' matches:
        - ${  - literal dollar sign and brace
        - ([^}]+)  - capture group: one or more non-} characters
        - }  - literal closing brace
        """
        if isinstance(obj, dict):
            return {k: cls._expand_env_vars(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [cls._expand_env_vars(item) for item in obj]
        elif isinstance(obj, str):
            # Replace ${VAR} with environment variable value
            def replace_env(match: re.Match) -> str:
                var_name = match.group(1)
                value = os.environ.get(var_name, "")
                if not value:
                    # Log a warning but don't fail - the value might not be needed
                    import logging
                    logging.warning(f"Environment variable {var_name} not set")
                return value

            return re.sub(r'\$\{([^}]+)\}', replace_env, obj)
        else:
            return obj


def get_default_companies() -> list[Company]:
    """
    Return the default list of companies to scrape.

    These are Netherlands-based tech companies using Greenhouse ATS.
    You can override this by setting 'companies' in your config.yaml.
    """
    from .models import ScraperType

    return [
        # Dutch HQ companies
        Company(name="Adyen", scraper_type=ScraperType.GREENHOUSE, board_id="adyen"),
        # Bitvavo may have changed their ATS - removing for now
        # Company(name="Bitvavo", scraper_type=ScraperType.GREENHOUSE, board_id="bitvavo"),
        Company(name="Catawiki", scraper_type=ScraperType.GREENHOUSE, board_id="catawiki"),
        Company(name="Flow Traders", scraper_type=ScraperType.GREENHOUSE, board_id="flowtraders"),
        Company(name="IMC Trading", scraper_type=ScraperType.GREENHOUSE, board_id="imc"),
        Company(name="Optiver", scraper_type=ScraperType.GREENHOUSE, board_id="optiver"),

        # Amsterdam office companies
        Company(name="Radix Trading", scraper_type=ScraperType.GREENHOUSE, board_id="radixexperienced"),
        Company(name="Databricks", scraper_type=ScraperType.GREENHOUSE, board_id="databricks"),
        Company(name="Stripe", scraper_type=ScraperType.GREENHOUSE, board_id="stripe"),
        Company(name="Miro", scraper_type=ScraperType.GREENHOUSE, board_id="realtimeboardglobal"),
    ]
