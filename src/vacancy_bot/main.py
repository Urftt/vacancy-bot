"""
Main orchestration module - ties everything together.

LEARNING NOTE: Application Architecture
---------------------------------------
This module is the "glue" that connects all components:

    config.py   -> Load settings
        |
        v
    scrapers/   -> Fetch jobs from APIs
        |
        v
    models.py   -> Validate and structure data
        |
        v
    database.py -> Store and deduplicate
        |
        v
    (Future: notifier.py -> Send emails)

The main() function is the entry point that orchestrates this flow.
"""

import asyncio
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from .config import Config, get_default_companies
from .database import Database
from .models import Job, ScrapeResult
from .scrapers import get_scraper

logger = logging.getLogger(__name__)


def setup_logging(level: str = "INFO", log_file: str | None = None) -> None:
    """
    Configure logging for the application.

    LEARNING NOTE: Logging Best Practices
    -------------------------------------
    Instead of print() statements, use logging because:
    1. LEVELS: DEBUG, INFO, WARNING, ERROR let you control verbosity
    2. FORMAT: Timestamps, module names, line numbers automatically
    3. ROUTING: Log to file, console, or both
    4. FILTERING: Show only errors in prod, everything in dev

    The format string uses these placeholders:
    - %(asctime)s: Timestamp
    - %(name)s: Logger name (usually module name)
    - %(levelname)s: DEBUG/INFO/WARNING/ERROR
    - %(message)s: Your log message
    """
    # Create formatter
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Console handler (always)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # File handler (optional)
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
        logger.info(f"Logging to file: {log_path}")


async def scrape_company(
    company_config,
    client: httpx.AsyncClient,
    config: Config,
) -> tuple[ScrapeResult, list[Job]]:
    """
    Scrape a single company and return results.

    LEARNING NOTE: Error Isolation
    ------------------------------
    We wrap each company scrape in try/except so one failure
    doesn't stop the entire run. This is "graceful degradation":
    - Company A fails -> log error, continue
    - Company B succeeds -> store jobs
    - Company C fails -> log error, continue

    At the end, we report what worked and what didn't.
    """
    scraper = get_scraper(company_config, client, config)
    return await scraper.scrape_and_get_jobs()


async def run_scraper(
    config: Config,
    company_filter: str | None = None,
    verbose: bool = False,
) -> tuple[list[ScrapeResult], list[Job]]:
    """
    Main scraping workflow.

    LEARNING NOTE: Async HTTP Client
    --------------------------------
    We create ONE httpx.AsyncClient and share it across all scrapers.
    Benefits:
    1. Connection pooling - reuse TCP connections
    2. HTTP/2 multiplexing - multiple requests per connection
    3. Shared settings - timeout, headers applied to all requests

    The 'async with' ensures the client is properly closed when done.

    Args:
        config: Application configuration
        company_filter: If set, only scrape this company (case-insensitive)
        verbose: If True, print detailed output

    Returns:
        Tuple of (list of ScrapeResults, list of matched Jobs)
    """
    # Get companies to scrape
    companies = config.companies or get_default_companies()

    # Filter to enabled companies only
    companies = [c for c in companies if c.enabled]

    # Filter to specific company if requested
    if company_filter:
        companies = [
            c for c in companies
            if c.name.lower() == company_filter.lower()
        ]
        if not companies:
            logger.error(f"Company '{company_filter}' not found in config")
            return [], []

    logger.info(f"Scraping {len(companies)} companies...")

    all_results: list[ScrapeResult] = []
    all_jobs: list[Job] = []

    # Create shared HTTP client
    # LEARNING: httpx.AsyncClient is the async version of requests.Session
    async with httpx.AsyncClient(
        headers={"User-Agent": config.scraping.user_agent},
        timeout=config.scraping.request_timeout,
        follow_redirects=True,
    ) as client:

        # Scrape each company sequentially
        # LEARNING: We could parallelize with asyncio.gather(), but
        # sequential is more polite and easier to debug
        for company in companies:
            try:
                result, jobs = await scrape_company(company, client, config)
                all_results.append(result)
                all_jobs.extend(jobs)

                if verbose and jobs:
                    print(f"\n{company.name}: {len(jobs)} matching jobs")
                    for job in jobs[:5]:  # Show first 5
                        print(f"  - {job.title} ({job.location.raw})")
                    if len(jobs) > 5:
                        print(f"  ... and {len(jobs) - 5} more")

                # Be polite: wait between requests
                # LEARNING: This prevents hammering servers and reduces
                # chance of being rate-limited or blocked
                await asyncio.sleep(config.scraping.delay_between_requests)

            except Exception as e:
                logger.error(f"Unexpected error scraping {company.name}: {e}")
                all_results.append(ScrapeResult(
                    company=company.name,
                    success=False,
                    error_message=str(e),
                ))

    return all_results, all_jobs


def print_summary(results: list[ScrapeResult], new_jobs: int, total_jobs: int) -> None:
    """Print a summary of the scrape run."""
    print("\n" + "=" * 60)
    print("SCRAPE SUMMARY")
    print("=" * 60)

    successful = sum(1 for r in results if r.success)
    failed = len(results) - successful

    print(f"Companies scraped: {len(results)} ({successful} success, {failed} failed)")
    print(f"Jobs found: {total_jobs}")
    print(f"New jobs: {new_jobs}")

    if failed > 0:
        print("\nFailed companies:")
        for r in results:
            if not r.success:
                print(f"  - {r.company}: {r.error_message}")

    print("=" * 60)


async def main_async(
    config_path: str = "config.yaml",
    company: str | None = None,
    verbose: bool = False,
    stats_only: bool = False,
) -> None:
    """
    Async main function - the actual entry point logic.

    LEARNING NOTE: Why separate main() and main_async()?
    ---------------------------------------------------
    Python's asyncio requires an event loop to run async code.
    The pattern is:
    1. main() - synchronous, sets up args, calls asyncio.run()
    2. main_async() - async, does the actual work

    This separation keeps the async code clean and testable.
    """
    # Load configuration
    config = Config.load(config_path)

    # Setup logging
    setup_logging(
        level="DEBUG" if verbose else config.logging.level,
        log_file=config.logging.log_file,
    )

    logger.info("Vacancy Bot starting...")

    # Initialize database
    db_path = Path(config.data_dir) / "vacancies.db"
    db = Database(db_path)
    db.initialize()

    # Stats only mode
    if stats_only:
        with db:
            stats = db.get_stats()
            print("\nDatabase Statistics:")
            print(f"  Total jobs: {stats['total_jobs']}")
            print(f"  Unnotified: {stats['unnotified']}")
            print("\n  Jobs by company:")
            for company_name, count in stats["by_company"].items():
                print(f"    {company_name}: {count}")
        return

    # Run the scraper
    results, jobs = await run_scraper(config, company_filter=company, verbose=verbose)

    # Store jobs in database
    with db:
        inserted, skipped = db.insert_jobs(jobs)

    # Print summary
    print_summary(results, new_jobs=inserted, total_jobs=len(jobs))

    # Show new jobs
    if inserted > 0 and verbose:
        print(f"\n{inserted} NEW JOBS:")
        # Get newly inserted jobs (within last minute)
        with db:
            recent = db.get_jobs_since(datetime.utcnow() - timedelta(minutes=1))
            for job in recent[:10]:
                print(f"  [{job['company']}] {job['title']}")
                print(f"    {job['url']}")
                print()

    logger.info("Vacancy Bot finished")
