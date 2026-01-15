"""
CLI entry point for the vacancy bot.

LEARNING NOTE: __main__.py
--------------------------
This file is special in Python. When you run:
    python -m vacancy_bot

Python looks for __main__.py in the vacancy_bot package and runs it.
This is the standard way to make a package runnable as a script.

Alternative would be a script entry point in pyproject.toml:
    [project.scripts]
    vacancy-bot = "vacancy_bot.__main__:main"

Which lets you run: vacancy-bot (after pip install)
"""

import argparse
import asyncio
import sys

from . import __version__


def main() -> None:
    """
    Parse arguments and run the scraper.

    LEARNING NOTE: argparse
    -----------------------
    argparse is Python's built-in argument parser. It:
    1. Parses sys.argv into named arguments
    2. Generates --help automatically
    3. Validates types and choices
    4. Provides defaults

    For simple CLIs, argparse is great. For complex ones,
    consider 'click' or 'typer' libraries.
    """
    parser = argparse.ArgumentParser(
        description="Job vacancy scraper for Data Science/ML positions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run with default config
  python -m vacancy_bot

  # Verbose output
  python -m vacancy_bot -v

  # Scrape only one company
  python -m vacancy_bot --company Adyen

  # Show database statistics
  python -m vacancy_bot --stats

  # Use custom config file
  python -m vacancy_bot --config my-config.yaml
        """,
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"vacancy-bot {__version__}",
    )

    parser.add_argument(
        "-c", "--config",
        default="config.yaml",
        help="Path to config file (default: config.yaml)",
    )

    parser.add_argument(
        "--company",
        help="Scrape only this company (case-insensitive)",
    )

    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Show detailed output including matched jobs",
    )

    parser.add_argument(
        "--stats",
        action="store_true",
        help="Show database statistics and exit",
    )

    args = parser.parse_args()

    # Import here to avoid circular imports and speed up --help
    from .main import main_async

    # Run the async main function
    # LEARNING: asyncio.run() creates an event loop, runs the coroutine,
    # and cleans up afterward. It's the standard way to run async code
    # from synchronous code.
    try:
        asyncio.run(main_async(
            config_path=args.config,
            company=args.company,
            verbose=args.verbose,
            stats_only=args.stats,
        ))
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
