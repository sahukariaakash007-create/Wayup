"""
database.py - SQLite database setup, helpers, and demo data seeding for WayUp.

Tables:
    1. users
    2. opportunities
    3. applications
    4. saved_opportunities
"""

import os
import sqlite3
from werkzeug.security import generate_password_hash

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
    """Create the four core tables and seed demo data if the database is empty."""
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
                google_sheet_url TEXT,
                google_sheet_id TEXT,
                google_sheet_name TEXT DEFAULT 'Form Responses 1',
                google_sheet_connected INTEGER NOT NULL DEFAULT 0,
                google_sheet_status TEXT NOT NULL DEFAULT 'Not connected',
                google_sheet_error TEXT,
                google_sheet_last_sync TEXT,
                google_sheet_headers_json TEXT,
                google_sheet_col_map_json TEXT,
                google_sheet_imported_count INTEGER NOT NULL DEFAULT 0,
                google_sheet_matched_count INTEGER NOT NULL DEFAULT 0,
                is_demo INTEGER NOT NULL DEFAULT 0,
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
                form_email TEXT,
                form_student_name TEXT,
                form_match_status TEXT NOT NULL DEFAULT 'Unmatched',
                email_status TEXT NOT NULL DEFAULT 'Pending',
                email_sent_at TEXT,
                email_error TEXT,
                UNIQUE (student_id, opportunity_id),
                FOREIGN KEY (student_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS form_responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opportunity_id INTEGER NOT NULL,
                submitted_email TEXT NOT NULL,
                submitted_name TEXT DEFAULT '',
                submitted_reg_code TEXT DEFAULT '',
                extra_fields_json TEXT DEFAULT '{}',
                match_status TEXT NOT NULL DEFAULT 'Needs review'
                    CHECK(match_status IN ('Matched', 'Needs review')),
                matched_application_id INTEGER,
                imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (opportunity_id, submitted_email, submitted_reg_code),
                FOREIGN KEY (opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE,
                FOREIGN KEY (matched_application_id) REFERENCES applications (id) ON DELETE SET NULL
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
        # Safe non-destructive migration for existing databases missing Google Sheets columns
        opp_cols = {row[1] for row in conn.execute("PRAGMA table_info(opportunities)").fetchall()}
        opp_migrations = [
            ("registration_link", "TEXT"),
            ("google_sheet_url", "TEXT"),
            ("google_sheet_id", "TEXT"),
            ("google_sheet_name", "TEXT DEFAULT 'Form Responses 1'"),
            ("google_sheet_connected", "INTEGER NOT NULL DEFAULT 0"),
            ("google_sheet_status", "TEXT NOT NULL DEFAULT 'Not connected'"),
            ("google_sheet_error", "TEXT"),
            ("google_sheet_last_sync", "TEXT"),
            ("google_sheet_headers_json", "TEXT"),
            ("google_sheet_col_map_json", "TEXT"),
            ("google_sheet_imported_count", "INTEGER NOT NULL DEFAULT 0"),
            ("google_sheet_matched_count", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for col_name, col_def in opp_migrations:
            if col_name not in opp_cols:
                conn.execute(f"ALTER TABLE opportunities ADD COLUMN {col_name} {col_def}")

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

        # Safe non-destructive migrations for Google Form matching & email delivery tracking columns
        app_cols = {row[1] for row in conn.execute("PRAGMA table_info(applications)").fetchall()}
        app_migrations = [
            ("registration_code", "TEXT"),
            ("form_email", "TEXT"),
            ("form_student_name", "TEXT"),
            ("form_match_status", "TEXT NOT NULL DEFAULT 'Unmatched'"),
            ("email_status", "TEXT NOT NULL DEFAULT 'Not sent'"),
            ("email_sent_at", "TEXT"),
            ("email_error", "TEXT"),
        ]
        for col_name, col_def in app_migrations:
            if col_name not in app_cols:
                conn.execute(f"ALTER TABLE applications ADD COLUMN {col_name} {col_def}")

        # Backfill unique Registration IDs for any existing application records
        missing_codes = conn.execute(
            "SELECT id FROM applications WHERE registration_code IS NULL OR registration_code = ''"
        ).fetchall()
        for row in missing_codes:
            conn.execute(
                "UPDATE applications SET registration_code = ? WHERE id = ?",
                (f"WU-{row['id']:05d}", row["id"]),
            )

        # Normalize legacy 'Not sent' email_status label to 'Pending'
        conn.execute(
            "UPDATE applications SET email_status = 'Pending' WHERE email_status IS NULL OR email_status = '' OR email_status = 'Not sent'"
        )

        # Safe non-destructive migration for form_responses.extra_fields_json
        fr_cols = {row[1] for row in conn.execute("PRAGMA table_info(form_responses)").fetchall()}
        if "extra_fields_json" not in fr_cols:
            conn.execute("ALTER TABLE form_responses ADD COLUMN extra_fields_json TEXT DEFAULT '{}'")

        conn.commit()
        seed_demo_data(conn)
    finally:
        conn.close()


def seed_demo_data(conn):
    """Populate initial demo login accounts once. Opportunities start empty so only admin-posted listings are stored."""
    existing = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing > 0:
        return

    student_pw = generate_password_hash("student123")
    admin_pw = generate_password_hash("admin123")

    # 3 Demo Students
    students = [
        (
            "Aarav Sharma",
            "aarav@student.edu",
            student_pw,
            "student",
            None,
            None,
            None,
            "National Institute of Engineering",
            "Computer Science",
            2027,
            "Python, HTML, CSS, Flask, SQL",
            "Web Development, Backend Systems, Civic Tech Hackathons",
        ),
        (
            "Priya Nair",
            "priya@student.edu",
            student_pw,
            "student",
            None,
            None,
            None,
            "St. Xavier's Technical College",
            "Information Technology",
            2026,
            "JavaScript, HTML, CSS, UI/UX, Figma",
            "Frontend Design, Design Sprints, Product Prototyping",
        ),
        (
            "Rohan Verma",
            "rohan@student.edu",
            student_pw,
            "student",
            None,
            None,
            None,
            "Greenfield Engineering College",
            "Data Science",
            2027,
            "Python, SQL, Data Analysis, Pandas, Excel, C++",
            "Analytics, Open Data Challenges, FinTech Internships",
        ),
    ]

    # 2 Company Managers + 2 College Organizers
    admins = [
        (
            "Ananya Mehta",
            "hr@technova.com",
            admin_pw,
            "admin",
            "company_manager",
            "TechNova Solutions",
            "A growing software engineering company building web tools and developer platforms for modern teams.",
            None,
            None,
            None,
            "",
            "",
        ),
        (
            "Vikram Kapoor",
            "talent@cloudpulse.io",
            admin_pw,
            "admin",
            "company_manager",
            "CloudPulse Labs",
            "Data infrastructure and cloud analytics firm offering hands-on student engineering internships.",
            None,
            None,
            None,
            "",
            "",
        ),
        (
            "Dr. Sneha Kulkarni",
            "events@mitpune.edu",
            admin_pw,
            "admin",
            "college_organizer",
            "MIT Tech Institute",
            "Annual student innovation cell hosting inter-college coding sprints, buildathons, and UI design jams.",
            None,
            None,
            None,
            "",
            "",
        ),
        (
            "Prof. Rajesh Iyer",
            "hacks@greenfield.edu",
            admin_pw,
            "admin",
            "college_organizer",
            "Greenfield Engineering College",
            "Department of Computing organizing sustainability and open-data hackathons for undergraduate students.",
            None,
            None,
            None,
            "",
            "",
        ),
    ]

    insert_user_sql = """
        INSERT INTO users (
            name, email, password_hash, role, organizer_type,
            organization_name, organization_description,
            college, branch, graduation_year, skills, interests
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    conn.executemany(insert_user_sql, students + admins)
    conn.commit()
