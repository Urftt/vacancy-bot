# Vacancy Bot - Project Documentation

## Project Goal

Build a job vacancy scraper that monitors tech companies for Data Science/ML positions in the Netherlands and notifies me of new postings. This project is both functional (find jobs) and educational (learn web scraping).

---

## Requirements

### Core Requirements
- [x] Monitor tech companies' career pages daily
- [x] Filter for specific job titles (Data Scientist, ML Engineer, etc.)
- [x] Store results in SQLite database to track new vs seen postings
- [ ] Send email notification for new matches
- [ ] Run as daily cron job
- [x] Log all activity for debugging

### Job Filters
- [x] Title patterns: "data scientist", "ml engineer", "machine learning", "applied scientist", "mlops"
- [x] Location: Netherlands/Amsterdam (not fully remote)
- [x] Exclude: Internships, Junior roles, Student positions

### Technical Requirements
- [x] Python 3.10+
- [x] Async HTTP with httpx
- [x] Pydantic for data validation
- [x] SQLite for persistence
- [x] uv for package management

---

## Target Companies

### Phase 1: Greenhouse ATS (Implemented)

| Company | Board ID | Location | Status |
|---------|----------|----------|--------|
| Adyen | `adyen` | Amsterdam (HQ) | Working |
| Catawiki | `catawiki` | Amsterdam (HQ) | Working |
| Flow Traders | `flowtraders` | Amsterdam (HQ) | Working |
| IMC Trading | `imc` | Amsterdam (HQ) | Working |
| Optiver | `optiver` | Amsterdam (HQ) | Working |
| Radix Trading | `radixexperienced` | Amsterdam | Working |
| Databricks | `databricks` | Amsterdam | Working |
| Stripe | `stripe` | Amsterdam | Working |
| Miro | `realtimeboardglobal` | Amsterdam | Working |

### Phase 2: SmartRecruiters (Not Started)

| Company | URL | Status |
|---------|-----|--------|
| Booking.com | careers.smartrecruiters.com/Bookingcom1 | Not implemented |

### Phase 3: Custom Scrapers (Not Started)

| Company | Notes | Status |
|---------|-------|--------|
| Uber | Amsterdam office, custom careers site | Not implemented |
| Atlassian | Amsterdam office | Not implemented |
| Amazon | Amsterdam office | Not implemented |

### Excluded (No Netherlands Office)

JetBrains, Reddit, Box, Elastic, Tower Research, DRW, Flexport, GitHub, MessageBird, Headlands Technologies

### Needs Investigation

| Company | Notes |
|---------|-------|
| Bitvavo | Was Greenhouse, now returns 404. May have changed ATS. |

---

## Features

### Implemented
- [x] Greenhouse API scraper (covers 9 companies)
- [x] SQLite database with deduplication via content hash
- [x] Job filtering by title, location, remote status
- [x] CLI with verbose mode (`-v`)
- [x] Single company mode (`--company`)
- [x] Database statistics (`--stats`)
- [x] Retry logic with exponential backoff
- [x] Comprehensive logging to file and console
- [x] YAML configuration with environment variable expansion

### Not Yet Implemented
- [ ] Email notifications
- [ ] Telegram bot integration
- [ ] SmartRecruiters scraper (HTML parsing)
- [ ] Custom scrapers for Uber/Atlassian/Amazon
- [ ] Cron job setup
- [ ] Web dashboard
- [ ] Salary extraction (when mentioned)
- [ ] Application tracking

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     __main__.py (CLI)                       │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      main.py (Orchestration)                │
│  1. Load config                                             │
│  2. Initialize database                                     │
│  3. For each company: scrape → filter → store               │
│  4. Print summary                                           │
└─────────────────────────────────────────────────────────────┘
         │              │              │
         ▼              ▼              ▼
   ┌──────────┐  ┌──────────────┐  ┌──────────┐
   │config.py │  │  scrapers/   │  │database.py│
   │  (YAML)  │  │              │  │ (SQLite)  │
   └──────────┘  │  base.py     │  └──────────┘
                 │  greenhouse.py│
                 └──────────────┘
                        │
                        ▼
              ┌──────────────────┐
              │  Greenhouse API  │
              │  (Public, no auth)│
              └──────────────────┘
```

---

## Data Model

### Job
```python
Job:
    external_id: str      # ID from source (Greenhouse job ID)
    company: str          # Company name
    title: str            # Job title
    url: str              # Direct link to posting
    location: Location    # Parsed location data
    department: str?      # Team/department
    posted_at: datetime?  # When posted
    scraped_at: datetime  # When we found it
    content_hash: str     # SHA256 for deduplication
```

### Location
```python
Location:
    raw: str              # Original string "Amsterdam, Netherlands"
    city: str?            # "Amsterdam"
    country: str?         # "Netherlands"
    is_remote: bool       # Detected as remote?
    is_netherlands: bool  # Is in NL?
```

---

## Configuration

### Default Filters (config.py)
```yaml
title_patterns:
  - "data scientist"
  - "machine learning"
  - "ml engineer"
  - "applied scientist"
  - "mlops"

exclude_patterns:
  - "intern"
  - "junior"
  - "student"

exclude_remote: true
require_netherlands: true
```

### Adding New Companies

1. Find the Greenhouse board ID:
   - Go to company careers page
   - Look for `boards.greenhouse.io/BOARD_ID` in URLs
   - Or check page source for greenhouse references

2. Add to `config.yaml`:
   ```yaml
   companies:
     - name: "New Company"
       scraper_type: greenhouse
       board_id: found_board_id
   ```

---

## TODO

### High Priority
- [ ] Set up cron job for daily runs
- [ ] Add email notifications
- [ ] Investigate Bitvavo's new careers page

### Medium Priority
- [ ] Add SmartRecruiters scraper for Booking.com
- [ ] Add more title patterns (e.g., "AI engineer", "research scientist")
- [ ] Improve location parsing for edge cases

### Low Priority / Nice to Have
- [ ] Telegram bot for notifications
- [ ] Web dashboard to browse jobs
- [ ] Track application status
- [ ] ML-based job relevance scoring
- [ ] Salary extraction from job descriptions

### Future Scrapers
- [ ] Custom scraper for Uber careers
- [ ] Custom scraper for Atlassian careers
- [ ] Custom scraper for Amazon.jobs

---

## Learning Notes

### Key Concepts Learned

1. **Async HTTP with httpx**
   - `async/await` for non-blocking requests
   - Shared client for connection pooling
   - HTTP/2 support for efficiency

2. **Pydantic Data Validation**
   - Type-safe models catch errors early
   - `computed_field` for derived values
   - `field_validator` for custom parsing

3. **Abstract Base Classes**
   - Template Method pattern for scrapers
   - Shared filtering logic in base class
   - Easy to add new scraper types

4. **Retry Logic with Tenacity**
   - Exponential backoff for failed requests
   - Configurable retry conditions
   - Clean decorator-based API

5. **SQLite Deduplication**
   - Content hash for identifying duplicates
   - `INSERT OR IGNORE` for safe inserts
   - Indexes for query performance

### Why Greenhouse API > HTML Scraping

| Aspect | API | HTML Scraping |
|--------|-----|---------------|
| Data format | Structured JSON | Parse DOM |
| Reliability | Stable contract | Breaks on redesign |
| Speed | Single request | Multiple pages |
| Blocking risk | Low | Higher |
| Maintenance | Minimal | Constant |

---

## Changelog

### 2026-01-15 - Initial Implementation
- Created project structure with uv
- Implemented Greenhouse scraper covering 9 companies
- Built SQLite database with deduplication
- Added CLI with verbose, single-company, and stats modes
- Found 3 matching jobs: Adyen, Catawiki, IMC Trading
- Fixed Miro board ID (was `miro`, now `realtimeboardglobal`)
- Removed Bitvavo (returns 404, needs investigation)

---

## Resources

- [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html)
- [httpx Documentation](https://www.python-httpx.org/)
- [Pydantic Documentation](https://docs.pydantic.dev/)
- [Tenacity Retry Library](https://tenacity.readthedocs.io/)
- [uv Package Manager](https://github.com/astral-sh/uv)
