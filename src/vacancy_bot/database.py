"""
SQLite database operations for storing and querying jobs.

LEARNING NOTE: Why SQLite?
--------------------------
SQLite is perfect for this project because:
1. ZERO SETUP: No server to install, just a file
2. PORTABLE: Database is a single file you can copy/backup
3. POWERFUL: Full SQL support, ACID transactions
4. SCALE: Handles millions of rows easily (we'll have hundreds)
5. PYTHON: Built-in sqlite3 module, no extra dependencies

For larger projects, you'd consider PostgreSQL or MySQL.
But for a personal job tracker, SQLite is ideal.

LEARNING NOTE: SQL Injection
----------------------------
Never concatenate user input into SQL strings:
    BAD:  f"SELECT * FROM jobs WHERE title = '{user_input}'"
    GOOD: cursor.execute("SELECT * FROM jobs WHERE title = ?", (user_input,))

Using ? placeholders lets SQLite safely escape values.
This prevents SQL injection attacks.
"""

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .models import Job

logger = logging.getLogger(__name__)


# SQL schema for creating the jobs table
# LEARNING: We use IF NOT EXISTS so running this multiple times is safe
CREATE_JOBS_TABLE = """
CREATE TABLE IF NOT EXISTS jobs (
    -- Primary key: auto-incrementing integer
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    -- Content hash for deduplication (unique constraint)
    -- This is the SHA256 hash of external_id + company + title + url
    content_hash TEXT NOT NULL UNIQUE,

    -- Job identification
    external_id TEXT NOT NULL,      -- ID from source (e.g., Greenhouse job ID)
    company TEXT NOT NULL,          -- Company name

    -- Job details
    title TEXT NOT NULL,
    url TEXT NOT NULL,

    -- Location data
    location_raw TEXT NOT NULL,     -- Original location string
    location_city TEXT,             -- Parsed city
    location_country TEXT,          -- Parsed country
    is_remote BOOLEAN DEFAULT FALSE,
    is_netherlands BOOLEAN DEFAULT FALSE,

    -- Additional info
    department TEXT,
    posted_at TEXT,                 -- ISO 8601 format

    -- Tracking timestamps
    scraped_at TEXT NOT NULL,       -- When we found this job
    first_seen_at TEXT NOT NULL,    -- First time we saw this job (same as scraped_at on insert)
    notified_at TEXT                -- When we sent email notification (NULL if not sent)
);

-- Indexes for common queries
-- LEARNING: Indexes speed up queries but slow down inserts
-- We add them on columns we filter/search by frequently
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
CREATE INDEX IF NOT EXISTS idx_jobs_content_hash ON jobs(content_hash);
CREATE INDEX IF NOT EXISTS idx_jobs_first_seen ON jobs(first_seen_at);
CREATE INDEX IF NOT EXISTS idx_jobs_notified ON jobs(notified_at);
"""

# SQL for inserting a new job
# LEARNING: INSERT OR IGNORE skips the insert if content_hash already exists
# This is our deduplication mechanism - same hash = same job
INSERT_JOB = """
INSERT OR IGNORE INTO jobs (
    content_hash, external_id, company, title, url,
    location_raw, location_city, location_country, is_remote, is_netherlands,
    department, posted_at, scraped_at, first_seen_at, notified_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

# SQL for querying jobs
SELECT_ALL_JOBS = """
SELECT * FROM jobs ORDER BY first_seen_at DESC
"""

SELECT_UNNOTIFIED_JOBS = """
SELECT * FROM jobs WHERE notified_at IS NULL ORDER BY first_seen_at DESC
"""

SELECT_RECENT_JOBS = """
SELECT * FROM jobs WHERE first_seen_at >= ? ORDER BY first_seen_at DESC
"""

UPDATE_NOTIFIED = """
UPDATE jobs SET notified_at = ? WHERE id = ?
"""


class Database:
    """
    SQLite database manager for job storage.

    LEARNING NOTE: Context Manager Pattern
    --------------------------------------
    This class uses Python's context manager pattern:

        with Database("jobs.db") as db:
            db.insert_jobs(jobs)

    The 'with' statement:
    1. Calls __enter__() -> opens database connection
    2. Runs your code
    3. Calls __exit__() -> closes connection, even if error occurred

    This ensures connections are always properly closed.
    """

    def __init__(self, db_path: str | Path) -> None:
        """
        Initialize database manager.

        Args:
            db_path: Path to SQLite database file (created if doesn't exist)
        """
        self.db_path = Path(db_path)
        self._connection: sqlite3.Connection | None = None

        # Ensure parent directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        """
        Open database connection.

        LEARNING NOTE: Row Factory
        --------------------------
        By default, sqlite3 returns rows as tuples:
            (1, "abc123", "Stripe", "Data Scientist", ...)

        With row_factory = sqlite3.Row, we get dict-like access:
            row["company"], row["title"], etc.

        This makes code more readable and less fragile to column order changes.
        """
        if self._connection is None:
            self._connection = sqlite3.connect(str(self.db_path))
            # Enable dict-like access to rows
            self._connection.row_factory = sqlite3.Row
            logger.debug(f"Connected to database: {self.db_path}")
        return self._connection

    def close(self) -> None:
        """Close database connection."""
        if self._connection:
            self._connection.close()
            self._connection = None
            logger.debug("Database connection closed")

    def __enter__(self) -> "Database":
        """Context manager entry - connect to database."""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - close connection."""
        self.close()

    def initialize(self) -> None:
        """
        Create tables if they don't exist.

        LEARNING NOTE: Schema Migrations
        --------------------------------
        In production apps, you'd use a migration system (like Alembic)
        to handle schema changes over time. For this project, we just
        use CREATE IF NOT EXISTS which is safe to run multiple times.

        If you need to change the schema later, you'd either:
        1. Drop and recreate (loses data)
        2. ALTER TABLE to add columns
        3. Create new table, copy data, drop old table
        """
        conn = self.connect()
        cursor = conn.cursor()
        cursor.executescript(CREATE_JOBS_TABLE)
        conn.commit()
        logger.info("Database initialized")

    def insert_job(self, job: Job) -> bool:
        """
        Insert a single job, returning True if it was new.

        LEARNING NOTE: Deduplication
        ----------------------------
        Thanks to UNIQUE constraint on content_hash and INSERT OR IGNORE:
        - If job is new (new hash): insert succeeds, rowcount = 1
        - If job exists (same hash): insert is ignored, rowcount = 0

        We return True/False so callers know if it was actually new.
        """
        conn = self.connect()
        cursor = conn.cursor()

        now = datetime.utcnow().isoformat()

        cursor.execute(INSERT_JOB, (
            job.content_hash,
            job.external_id,
            job.company,
            job.title,
            job.url,
            job.location.raw,
            job.location.city,
            job.location.country,
            job.location.is_remote,
            job.location.is_netherlands,
            job.department,
            job.posted_at.isoformat() if job.posted_at else None,
            job.scraped_at.isoformat(),
            now,  # first_seen_at
            None,  # notified_at (not notified yet)
        ))

        conn.commit()

        # rowcount tells us if insert actually happened
        return cursor.rowcount > 0

    def insert_jobs(self, jobs: list[Job]) -> tuple[int, int]:
        """
        Insert multiple jobs, returning (inserted, skipped) counts.

        LEARNING NOTE: Batch Operations
        --------------------------------
        For many inserts, it's more efficient to:
        1. Use executemany() instead of execute() in a loop
        2. Wrap in a transaction (BEGIN/COMMIT)

        However, we want individual insert status, so we loop.
        The transaction is still helpful for atomicity.
        """
        inserted = 0
        skipped = 0

        for job in jobs:
            if self.insert_job(job):
                inserted += 1
                logger.debug(f"New job: {job.company} - {job.title}")
            else:
                skipped += 1

        logger.info(f"Inserted {inserted} new jobs, skipped {skipped} existing")
        return inserted, skipped

    def get_all_jobs(self) -> list[dict]:
        """Get all jobs from database."""
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(SELECT_ALL_JOBS)
        return [dict(row) for row in cursor.fetchall()]

    def get_unnotified_jobs(self) -> list[dict]:
        """Get jobs that haven't been emailed yet."""
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(SELECT_UNNOTIFIED_JOBS)
        return [dict(row) for row in cursor.fetchall()]

    def get_jobs_since(self, since: datetime) -> list[dict]:
        """Get jobs first seen after a given datetime."""
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(SELECT_RECENT_JOBS, (since.isoformat(),))
        return [dict(row) for row in cursor.fetchall()]

    def mark_notified(self, job_ids: list[int]) -> None:
        """Mark jobs as notified (email sent)."""
        conn = self.connect()
        cursor = conn.cursor()
        now = datetime.utcnow().isoformat()

        for job_id in job_ids:
            cursor.execute(UPDATE_NOTIFIED, (now, job_id))

        conn.commit()
        logger.debug(f"Marked {len(job_ids)} jobs as notified")

    def get_stats(self) -> dict:
        """
        Get database statistics.

        LEARNING NOTE: SQL Aggregation
        ------------------------------
        We use GROUP BY to get counts per company.
        COALESCE handles NULL values (returns 0 if no rows).
        """
        conn = self.connect()
        cursor = conn.cursor()

        # Total jobs
        cursor.execute("SELECT COUNT(*) as total FROM jobs")
        total = cursor.fetchone()["total"]

        # Jobs per company
        cursor.execute("""
            SELECT company, COUNT(*) as count
            FROM jobs
            GROUP BY company
            ORDER BY count DESC
        """)
        by_company = {row["company"]: row["count"] for row in cursor.fetchall()}

        # Unnotified count
        cursor.execute("SELECT COUNT(*) as count FROM jobs WHERE notified_at IS NULL")
        unnotified = cursor.fetchone()["count"]

        return {
            "total_jobs": total,
            "by_company": by_company,
            "unnotified": unnotified,
        }
