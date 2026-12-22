"""
database.py - SQLite database setup and connection helpers for WayUp.

Tables:
    1. users
    2. opportunities
    3. applications
    4. saved_opportunities
"""

import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "wayup.db")


def get_db_path():
    """Allow overriding the database path via environment variable (useful for tests)."""
    return os.environ.get("WAYUP_DB_PATH", DEFAULT_DB_PATH)


def get_db_connection(db_path=None):
    """Open a SQLite connection with row access by column name and foreign keys enabled."""
    conn = sqlite3.connect(db_path or get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path=None):
    """Create the four core tables if they do not exist."""
    conn = get_db_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('student', 'admin')),
                organizer_type TEXT CHECK(organizer_type IN ('company_manager', 'college_organizer') OR organizer_type IS NULL),
                organization_name TEXT,
                organization_description TEXT,
                college TEXT,
                branch TEXT,
                graduation_year INTEGER,
                skills TEXT DEFAULT '',
                interests TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL CHECK(category IN ('internship', 'hackathon')),
                organization_name TEXT,
                description TEXT NOT NULL,
                required_skills TEXT DEFAULT '',
                location TEXT NOT NULL,
                mode TEXT NOT NULL,
                deadline TEXT NOT NULL,
                event_date TEXT,
                duration TEXT,
                stipend_or_prize TEXT,
                team_size TEXT,
                registration_link TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (admin_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                opportunity_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Registration unverified'
                    CHECK(status IN ('Pending', 'Accepted', 'Rejected', 'Registration unverified', 'Registration confirmed')),
                applied_at TEXT DEFAULT CURRENT_TIMESTAMP,
                registration_code TEXT,
                UNIQUE (student_id, opportunity_id),
                FOREIGN KEY (student_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS saved_opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                opportunity_id INTEGER NOT NULL,
                saved_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (student_id, opportunity_id),
                FOREIGN KEY (student_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
            );
            """
        )

        # Safe non-destructive migration for existing databases missing registration_link
        opp_cols = {row[1] for row in conn.execute("PRAGMA table_info(opportunities)").fetchall()}
        if "registration_link" not in opp_cols:
            conn.execute("ALTER TABLE opportunities ADD COLUMN registration_link TEXT")

        # Safe non-destructive migration to allow Registration unverified / confirmed statuses in applications
        app_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'applications'"
        ).fetchone()
        if app_sql_row and "Registration unverified" not in (app_sql_row[0] or ""):
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.executescript(
                    """
                    BEGIN;
                    CREATE TABLE applications_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        student_id INTEGER NOT NULL,
                        opportunity_id INTEGER NOT NULL,
                        status TEXT NOT NULL DEFAULT 'Registration unverified'
                            CHECK(status IN ('Pending', 'Accepted', 'Rejected', 'Registration unverified', 'Registration confirmed')),
                        applied_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (student_id, opportunity_id),
                        FOREIGN KEY (student_id) REFERENCES users (id) ON DELETE CASCADE,
                        FOREIGN KEY (opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
                    );
                    INSERT INTO applications_new (id, student_id, opportunity_id, status, applied_at)
                    SELECT id, student_id, opportunity_id, status, applied_at FROM applications;
                    DROP TABLE applications;
                    ALTER TABLE applications_new RENAME TO applications;
                    COMMIT;
                    """
                )
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.execute("PRAGMA foreign_keys = ON")

        # Safe non-destructive migration for registration_code column
        app_cols = {row[1] for row in conn.execute("PRAGMA table_info(applications)").fetchall()}
        if "registration_code" not in app_cols:
            conn.execute("ALTER TABLE applications ADD COLUMN registration_code TEXT")

        # Backfill unique Registration IDs for any existing application records
        missing_codes = conn.execute(
            "SELECT id FROM applications WHERE registration_code IS NULL OR registration_code = ''"
        ).fetchall()
        for row in missing_codes:
            conn.execute(
                "UPDATE applications SET registration_code = ? WHERE id = ?",
                (f"WU-{row['id']:05d}", row["id"]),
            )

        conn.commit()
    finally:
        conn.close()
