# Vacancy Bot

A Python job scraper that monitors tech company career pages for Data Science/ML positions in the Netherlands.

## Features

- Scrapes job listings from company career pages (Greenhouse ATS API)
- Filters by job title, location, and other criteria
- Stores jobs in SQLite database with deduplication
- Tracks new vs. seen postings
- Clean CLI with verbose mode for debugging

## Supported Companies

Currently monitors these companies with Netherlands offices:

| Company | ATS | Status |
|---------|-----|--------|
| Adyen | Greenhouse | Working |
| Catawiki | Greenhouse | Working |
| Flow Traders | Greenhouse | Working |
| IMC Trading | Greenhouse | Working |
| Optiver | Greenhouse | Working |
| Radix Trading | Greenhouse | Working |
| Databricks | Greenhouse | Working |
| Stripe | Greenhouse | Working |
| Miro | Greenhouse | Working |

## Quick Start

### 1. Install uv (if not installed)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env  # or restart your shell
```

### 2. Clone and setup

```bash
git clone <repo-url>
cd vacancy-bot
uv sync
```

### 3. Run the scraper

```bash
# Scrape all companies
uv run python -m vacancy_bot

# Verbose output (shows matching jobs)
uv run python -m vacancy_bot -v

# Scrape single company
uv run python -m vacancy_bot --company Adyen -v

# View database statistics
uv run python -m vacancy_bot --stats
```

## Configuration

Copy the example config and customize:

```bash
cp config.example.yaml config.yaml
```

### Filter Settings

Edit `config.yaml` to customize job filters:

```yaml
filters:
  # Job titles must contain one of these (case-insensitive)
  title_patterns:
    - "data scientist"
    - "machine learning"
    - "ml engineer"
    - "applied scientist"
    - "mlops"

  # Exclude these patterns from titles
  exclude_patterns:
    - "intern"
    - "junior"
    - "student"

  # Location filters
  exclude_remote: true          # Skip fully remote positions
  require_netherlands: true     # Only NL-based positions
```

### Adding Companies

Add companies in `config.yaml`:

```yaml
companies:
  - name: "Company Name"
    scraper_type: greenhouse
    board_id: company_board_id   # Find this in their careers URL
```

To find a Greenhouse board_id:
1. Go to company's careers page
2. Look for URLs like `boards.greenhouse.io/BOARD_ID/jobs`
3. Or check the page source for `greenhouse` references

## How It Works

### Architecture

```
config.yaml  →  main.py  →  scrapers/greenhouse.py  →  database.py
                  │                    │                    │
                  │                    ▼                    │
                  │            Greenhouse API               │
                  │                    │                    │
                  └────────────────────┴────────────────────┘
                                       │
                                       ▼
                              data/vacancies.db
```

### Deduplication

Jobs are deduplicated using a content hash of:
- External job ID
- Company name
- Job title
- Job URL

Running the scraper multiple times won't create duplicate entries.

### Filtering Pipeline

Jobs pass through these filters in order:
1. **Title match**: Must contain a target pattern (data scientist, ml engineer, etc.)
2. **Exclude patterns**: Skip if title contains "intern", "junior", etc.
3. **Netherlands filter**: Must mention NL/Amsterdam in location
4. **Remote filter**: Skip fully remote positions

## Project Structure

```
vacancy-bot/
├── src/vacancy_bot/
│   ├── __init__.py
│   ├── __main__.py      # CLI entry point
│   ├── main.py          # Orchestration
│   ├── models.py        # Pydantic data models
│   ├── config.py        # Configuration loading
│   ├── database.py      # SQLite operations
│   └── scrapers/
│       ├── __init__.py  # Scraper registry
│       ├── base.py      # Abstract base scraper
│       └── greenhouse.py # Greenhouse API scraper
├── data/                # Database (gitignored)
├── logs/                # Log files (gitignored)
├── config.yaml          # Your config (gitignored)
├── config.example.yaml  # Config template
└── pyproject.toml       # Project dependencies
```

## Database

Jobs are stored in SQLite at `data/vacancies.db`. You can query it directly:

```bash
sqlite3 data/vacancies.db "SELECT company, title, url FROM jobs ORDER BY first_seen_at DESC LIMIT 10"
```

Or use the stats command:

```bash
uv run python -m vacancy_bot --stats
```

## Future Enhancements

- [ ] Email notifications for new jobs
- [ ] Telegram bot integration
- [ ] SmartRecruiters scraper (for Booking.com)
- [ ] Web dashboard
- [ ] Cron job setup documentation

## Learning Resources

This project demonstrates several Python patterns:

- **Async HTTP** with `httpx`
- **Data validation** with Pydantic
- **Abstract base classes** for extensible scrapers
- **Context managers** for database connections
- **Retry logic** with tenacity

See the code comments for detailed explanations of each pattern.

## License

MIT
