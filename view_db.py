"""
view_db.py - Simple helper script to inspect all data stored in WayUp's SQLite database.

Usage:
    python view_db.py
"""

from database import get_db_connection, get_db_path


def main():
    db_path = get_db_path()
    print(f"Database file: {db_path}\n")
    conn = get_db_connection(db_path)

    print("=== USERS (Students & Admins) ===")
    users = conn.execute(
        """
        SELECT id, name, email, role, organizer_type, organization_name,
               college, branch, graduation_year, skills,
               substr(password_hash, 1, 24) || '...' AS password_hash_preview
        FROM users
        ORDER BY id
        """
    ).fetchall()
    for u in users:
        print(dict(u))
    print(f"Total users: {len(users)}\n")

    print("=== OPPORTUNITIES (Internships & Hackathons) ===")
    opps = conn.execute(
        """
        SELECT id, admin_id, title, category, organization_name,
               required_skills, location, mode, deadline, stipend_or_prize, is_demo
        FROM opportunities
        ORDER BY id
        """
    ).fetchall()
    for o in opps:
        print(dict(o))
    print(f"Total opportunities: {len(opps)}\n")

    print("=== APPLICATIONS ===")
    apps = conn.execute("SELECT * FROM applications ORDER BY id").fetchall()
    for a in apps:
        print(dict(a))
    print(f"Total applications: {len(apps)}\n")

    print("=== SAVED OPPORTUNITIES ===")
    saved = conn.execute("SELECT * FROM saved_opportunities ORDER BY id").fetchall()
    for s in saved:
        print(dict(s))
    print(f"Total saved: {len(saved)}")

    conn.close()


if __name__ == "__main__":
    main()
