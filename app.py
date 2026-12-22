"""
app.py - Main Flask application for WayUp – Intelligent Student Opportunity Discovery.

Features:
    - Session-based authentication with hashed passwords (Werkzeug)
    - Role-Based Access Control (Student vs. Admin: Company Manager / College Organizer)
    - CSRF token protection on all POST forms
    - SQLite database with parameterized queries and foreign keys
    - Rule-based skill matching (no AI / ML / external APIs)
    - Full student-to-organizer application lifecycle
"""

import os
import re
import secrets
import sqlite3
from datetime import date
from functools import wraps
from urllib.parse import urlparse

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db_connection, init_db
from matching import calculate_match, normalize_skills_string, parse_skills

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("WAYUP_SECRET_KEY", "wayup-hackathon-dev-key-change-in-prod")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
VALID_STATUSES = (
    "Registration unverified",
    "Registration confirmed",
    "Pending",
    "Accepted",
    "Rejected",
)
INTERNSHIP_MODES = ("Remote", "On-site")
HACKATHON_MODES = ("Online", "Offline")

# Ensure SQLite schema and demo data exist when the app starts
init_db()


# ---------------------------------------------------------------------------
# Database lifecycle & request context helpers
# ---------------------------------------------------------------------------

def get_db():
    """Return a per-request SQLite connection."""
    if "db" not in g:
        g.db = get_db_connection()
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    """Close the per-request SQLite connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_csrf_token():
    """Return or create a CSRF token stored in the user's session."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


@app.before_request
def load_user_and_check_csrf():
    """Load the currently logged-in user and validate CSRF tokens on POST requests."""
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        row = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row:
            g.user = row
        else:
            session.clear()

    if request.method == "POST":
        expected = session.get("csrf_token")
        provided = request.form.get("csrf_token", "")
        if not expected or not secrets.compare_digest(expected, provided):
            flash("Your session expired or the request was invalid. Please try again.", "error")
            return redirect(request.referrer or url_for("index"))


@app.context_processor
def inject_globals():
    """Expose commonly used helpers and state to all Jinja templates."""
    return {
        "current_user": g.user,
        "csrf_token": get_csrf_token,
        "today_iso": date.today().isoformat(),
        "parse_skills": parse_skills,
    }


# ---------------------------------------------------------------------------
# Utility & validation helpers
# ---------------------------------------------------------------------------

def is_expired(deadline_str):
    """Return True if an ISO deadline (YYYY-MM-DD) is strictly before today."""
    if not deadline_str:
        return False
    try:
        return date.fromisoformat(deadline_str) < date.today()
    except ValueError:
        return False


def is_valid_iso_date(date_str):
    """Validate YYYY-MM-DD date strings."""
    try:
        date.fromisoformat(date_str)
        return True
    except (TypeError, ValueError):
        return False


def is_valid_registration_url(url_str):
    """Accept only absolute HTTP or HTTPS URLs with a valid host and no whitespace."""
    if not url_str:
        return False
    cleaned = str(url_str).strip()
    if any(ch.isspace() for ch in cleaned):
        return False
    parsed = urlparse(cleaned)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _safe_next_url(target):
    """Allow only relative internal redirect URLs."""
    if not target:
        return None
    parsed = urlparse(target)
    if not parsed.scheme and not parsed.netloc and target.startswith("/"):
        return target
    return None


def _allowed_category_for_admin(admin_user):
    """Company managers post internships; college organizers post hackathons."""
    if admin_user["organizer_type"] == "company_manager":
        return "internship"
    return "hackathon"


def _allowed_modes_for_category(category):
    return INTERNSHIP_MODES if category == "internship" else HACKATHON_MODES


def _enrich_opportunity(opp_row, student_skills="", applied_map=None, saved_set=None):
    """
    Convert a SQLite Opportunity row into a template-friendly dictionary with
    match details, normalized skill tags, expiry state, and student action flags.
    """
    opp = dict(opp_row)
    opp["skills_list"] = parse_skills(opp.get("required_skills", ""))
    opp["expired"] = is_expired(opp.get("deadline"))
    opp["org_display"] = opp.get("organization_name") or opp.get("owner_org_name") or "Organizer"
    opp["match"] = calculate_match(student_skills, opp.get("required_skills", ""))
    opp["applied_status"] = applied_map.get(opp["id"]) if applied_map else None
    opp["is_saved"] = opp["id"] in saved_set if saved_set else False
    opp["has_valid_reg_url"] = is_valid_registration_url(opp.get("registration_link"))
    return opp


def _get_student_maps(db, student_id):
    """Fetch a student's application statuses and saved opportunity IDs."""
    applied_rows = db.execute(
        "SELECT opportunity_id, status FROM applications WHERE student_id = ?",
        (student_id,),
    ).fetchall()
    applied_map = {r["opportunity_id"]: r["status"] for r in applied_rows}

    saved_rows = db.execute(
        "SELECT opportunity_id FROM saved_opportunities WHERE student_id = ?",
        (student_id,),
    ).fetchall()
    saved_set = {r["opportunity_id"] for r in saved_rows}
    return applied_map, saved_set


def _fetch_all_opportunities(db):
    """Fetch all opportunities along with their organizer metadata."""
    return db.execute(
        """
        SELECT o.*, u.name AS owner_name, u.organization_name AS owner_org_name,
               u.organizer_type, u.organization_description AS owner_org_description,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id) AS applicant_count
        FROM opportunities o
        JOIN users u ON u.id = o.admin_id
        ORDER BY o.deadline ASC, o.id DESC
        """
    ).fetchall()


# ---------------------------------------------------------------------------
# Role-based access control decorators
# ---------------------------------------------------------------------------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in as a student to access that page.", "warning")
            return redirect(url_for("login", role="student", next=request.path))
        if g.user["role"] != "student":
            flash("That page is available to student accounts only.", "error")
            return redirect(url_for("admin_dashboard"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in as an organizer (admin) to access that page.", "warning")
            return redirect(url_for("login", role="admin", next=request.path))
        if g.user["role"] != "admin":
            flash("Access denied. Students cannot access organizer pages.", "error")
            return redirect(url_for("student_dashboard"))
        return view(*args, **kwargs)

    return wrapped


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """Public landing page introducing WayUp with featured demo highlights."""
    db = get_db()
    rows = _fetch_all_opportunities(db)
    student_skills = g.user["skills"] if (g.user and g.user["role"] == "student") else ""
    applied_map, saved_set = (
        _get_student_maps(db, g.user["id"]) if (g.user and g.user["role"] == "student") else ({}, set())
    )

    all_opps = [_enrich_opportunity(r, student_skills, applied_map, saved_set) for r in rows]
    active_opps = [o for o in all_opps if not o["expired"]]

    if g.user and g.user["role"] == "student":
        active_opps.sort(key=lambda o: (-o["match"]["percentage"], o["deadline"]))

    stats = {
        "hackathons": sum(1 for o in all_opps if o["category"] == "hackathon"),
        "internships": sum(1 for o in all_opps if o["category"] == "internship"),
        "organizers": db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0],
        "students": db.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0],
    }
    return render_template("index.html", featured=active_opps[:3], stats=stats)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Common login page supporting Student Login and Admin Login tabs."""
    if g.user is not None:
        return redirect(url_for("student_dashboard" if g.user["role"] == "student" else "admin_dashboard"))

    selected_role = request.values.get("role", "student")
    if selected_role not in ("student", "admin"):
        selected_role = "student"

    next_url = _safe_next_url(request.values.get("next"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both your email address and password.", "error")
            return render_template("login.html", selected_role=selected_role, next_url=next_url, email=email)

        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user is None:
            flash(
                f"No account found for {email}. Please register first on the Create Account page — "
                "your email, password (securely hashed), and skills are saved in the SQLite database.",
                "error",
            )
            return render_template("login.html", selected_role=selected_role, next_url=next_url, email=email)

        if not check_password_hash(user["password_hash"], password):
            flash("Incorrect password for this account. Please check your password and try again.", "error")
            return render_template("login.html", selected_role=selected_role, next_url=next_url, email=email)

        if user["role"] != selected_role:
            role_label = "Student" if user["role"] == "student" else "Admin (Organizer)"
            flash(
                f"This account is registered as a {role_label}. Please switch to the {role_label} Login tab.",
                "warning",
            )
            return render_template("login.html", selected_role=user["role"], next_url=next_url, email=email)

        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        session["csrf_token"] = secrets.token_hex(16)

        flash(f"Welcome back, {user['name']}!", "success")
        if next_url:
            if user["role"] == "student" and next_url.startswith("/admin"):
                return redirect(url_for("student_dashboard"))
            if user["role"] == "admin" and next_url.startswith("/student"):
                return redirect(url_for("admin_dashboard"))
            return redirect(next_url)

        return redirect(url_for("student_dashboard" if user["role"] == "student" else "admin_dashboard"))

    return render_template("login.html", selected_role=selected_role, next_url=next_url, email="")


@app.route("/register", methods=["GET", "POST"])
def register():
    """Separate Student and Organizer registration forms on one clean page."""
    if g.user is not None:
        return redirect(url_for("student_dashboard" if g.user["role"] == "student" else "admin_dashboard"))

    selected_role = request.values.get("role", "student")
    if selected_role not in ("student", "admin"):
        selected_role = "student"

    form_data = {}

    if request.method == "POST":
        form_data = request.form.to_dict()
        db = get_db()

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = []
        if not name:
            errors.append("Full name is required.")
        if not email or not EMAIL_RE.match(email):
            errors.append("Please provide a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if "confirm_password" in request.form and password != confirm_password:
            errors.append("Passwords do not match.")

        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            errors.append("An account with this email already exists.")

        if selected_role == "student":
            college = request.form.get("college", "").strip()
            branch = request.form.get("branch", "").strip()
            grad_year_raw = request.form.get("graduation_year", "").strip()
            skills = normalize_skills_string(request.form.get("skills", ""))
            interests = request.form.get("interests", "").strip()

            if not college:
                errors.append("College name is required.")
            if not branch:
                errors.append("Branch is required.")

            grad_year = None
            try:
                grad_year = int(grad_year_raw)
                if grad_year < 2000 or grad_year > 2040:
                    errors.append("Graduation year must be between 2000 and 2040.")
            except ValueError:
                errors.append("Please enter a valid graduation year.")

            if errors:
                for err in errors:
                    flash(err, "error")
                return render_template("register.html", selected_role=selected_role, form_data=form_data)

            pw_hash = generate_password_hash(password)
            cur = db.execute(
                """
                INSERT INTO users (name, email, password_hash, role, college, branch, graduation_year, skills, interests)
                VALUES (?, ?, ?, 'student', ?, ?, ?, ?, ?)
                """,
                (name, email, pw_hash, college, branch, grad_year, skills, interests),
            )
            db.commit()

            session.clear()
            session["user_id"] = cur.lastrowid
            session["role"] = "student"
            session["csrf_token"] = secrets.token_hex(16)
            flash("Student account created! Explore opportunities matched to your skills.", "success")
            return redirect(url_for("student_dashboard"))

        # Admin (Organizer) registration
        organizer_type = request.form.get("organizer_type", "").strip()
        organization_name = request.form.get("organization_name", "").strip()
        organization_description = request.form.get("organization_description", "").strip()

        if organizer_type not in ("company_manager", "college_organizer"):
            errors.append("Please select a valid organizer type.")
        if not organization_name:
            errors.append("Company or college name is required.")
        if not organization_description:
            errors.append("Organization description is required.")

        if errors:
            for err in errors:
                flash(err, "error")
            return render_template("register.html", selected_role=selected_role, form_data=form_data)

        pw_hash = generate_password_hash(password)
        cur = db.execute(
            """
            INSERT INTO users (
                name, email, password_hash, role, organizer_type,
                organization_name, organization_description
            ) VALUES (?, ?, ?, 'admin', ?, ?, ?)
            """,
            (name, email, pw_hash, organizer_type, organization_name, organization_description),
        )
        db.commit()

        session.clear()
        session["user_id"] = cur.lastrowid
        session["role"] = "admin"
        session["csrf_token"] = secrets.token_hex(16)
        flash(
            "Organizer account created! (Demo mode: instant access enabled. Production requires verification.)",
            "success",
        )
        return redirect(url_for("admin_dashboard"))

    return render_template("register.html", selected_role=selected_role, form_data=form_data)


@app.route("/logout", methods=["POST"])
def logout():
    """Clear the session and return to the home page."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Shared Opportunity Discovery & Details
# ---------------------------------------------------------------------------

@app.route("/explore")
def explore():
    """Common Explore Opportunities page with Hackathons and Internships plus search/filters."""
    db = get_db()
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip().lower()
    skill_filter = request.args.get("skill", "").strip()
    mode_filter = request.args.get("mode", "").strip()
    hide_expired = request.args.get("hide_expired", "") == "1"

    is_student = g.user is not None and g.user["role"] == "student"
    student_skills = g.user["skills"] if is_student else ""
    applied_map, saved_set = _get_student_maps(db, g.user["id"]) if is_student else ({}, set())

    raw_rows = _fetch_all_opportunities(db)
    all_opps = [_enrich_opportunity(r, student_skills, applied_map, saved_set) for r in raw_rows]

    # Build distinct skill & mode options for filter dropdowns
    skill_options_map = {}
    mode_options = set()
    for o in all_opps:
        for s in o["skills_list"]:
            skill_options_map.setdefault(s.lower(), s)
        if o["mode"]:
            mode_options.add(o["mode"])

    filtered = []
    q_low = query.lower()
    skill_low = skill_filter.lower()
    mode_low = mode_filter.lower()

    for o in all_opps:
        if category in ("hackathon", "internship") and o["category"] != category:
            continue
        if hide_expired and o["expired"]:
            continue
        if mode_low and o["mode"].lower() != mode_low:
            continue
        if skill_low and not any(s.lower() == skill_low for s in o["skills_list"]):
            continue
        if q_low:
            haystack = " ".join(
                [
                    o["title"] or "",
                    o["org_display"] or "",
                    o["description"] or "",
                    o["required_skills"] or "",
                    o["location"] or "",
                ]
            ).lower()
            if q_low not in haystack:
                continue
        filtered.append(o)

    if is_student:
        # Show non-expired matches first, sorted by highest match %
        filtered.sort(key=lambda o: (o["expired"], -o["match"]["percentage"], o["deadline"]))
    else:
        filtered.sort(key=lambda o: (o["expired"], o["deadline"]))

    counts = {
        "all": len(filtered),
        "hackathon": sum(1 for o in filtered if o["category"] == "hackathon"),
        "internship": sum(1 for o in filtered if o["category"] == "internship"),
    }

    return render_template(
        "explore.html",
        opportunities=filtered,
        counts=counts,
        filters={
            "q": query,
            "category": category,
            "skill": skill_filter,
            "mode": mode_filter,
            "hide_expired": hide_expired,
        },
        skill_options=sorted(skill_options_map.values(), key=lambda s: s.lower()),
        mode_options=sorted(mode_options),
        is_student=is_student,
    )


@app.route("/opportunity/<int:opp_id>")
def opportunity_detail(opp_id):
    """Detailed view showing description, metadata, skill matching breakdown, Apply & Save."""
    db = get_db()
    row = db.execute(
        """
        SELECT o.*, u.name AS owner_name, u.organization_name AS owner_org_name,
               u.organizer_type, u.organization_description AS owner_org_description,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id) AS applicant_count
        FROM opportunities o
        JOIN users u ON u.id = o.admin_id
        WHERE o.id = ?
        """,
        (opp_id,),
    ).fetchone()

    if row is None:
        abort(404)

    is_student = g.user is not None and g.user["role"] == "student"
    is_owner = g.user is not None and g.user["role"] == "admin" and g.user["id"] == row["admin_id"]
    student_skills = g.user["skills"] if is_student else ""
    applied_map, saved_set = _get_student_maps(db, g.user["id"]) if is_student else ({}, set())

    student_reg_code = None
    if is_student:
        code_row = db.execute(
            "SELECT registration_code FROM applications WHERE student_id = ? AND opportunity_id = ?",
            (g.user["id"], opp_id),
        ).fetchone()
        if code_row:
            student_reg_code = code_row["registration_code"]

    opp = _enrich_opportunity(row, student_skills, applied_map, saved_set)
    return render_template(
        "opportunity_detail.html",
        opp=opp,
        is_student=is_student,
        is_owner=is_owner,
        student_reg_code=student_reg_code,
    )


# ---------------------------------------------------------------------------
# Student pages
# ---------------------------------------------------------------------------

@app.route("/student/dashboard")
@student_required
def student_dashboard():
    """Student home dashboard with stats, profile summary, and skill-matched recommendations."""
    db = get_db()
    student = g.user
    applied_map, saved_set = _get_student_maps(db, student["id"])

    raw_rows = _fetch_all_opportunities(db)
    all_opps = [_enrich_opportunity(r, student["skills"], applied_map, saved_set) for r in raw_rows]

    active_hackathons = [o for o in all_opps if o["category"] == "hackathon" and not o["expired"]]
    active_internships = [o for o in all_opps if o["category"] == "internship" and not o["expired"]]

    active_hackathons.sort(key=lambda o: (-o["match"]["percentage"], o["deadline"]))
    active_internships.sort(key=lambda o: (-o["match"]["percentage"], o["deadline"]))

    stats = {
        "total_applications": len(applied_map),
        "pending_applications": sum(
            1 for status in applied_map.values() if status in ("Pending", "Registration unverified")
        ),
        "accepted_applications": sum(
            1 for status in applied_map.values() if status in ("Accepted", "Registration confirmed")
        ),
        "saved_count": len(saved_set),
    }

    return render_template(
        "student_dashboard.html",
        student=student,
        student_skills=parse_skills(student["skills"]),
        recommended_hackathons=active_hackathons[:3],
        recommended_internships=active_internships[:3],
        stats=stats,
    )


@app.route("/student/apply/<int:opp_id>", methods=["POST"])
@student_required
def apply_opportunity(opp_id):
    """Record student's interest without duplicating, then redirect to the organizer's registration URL."""
    db = get_db()
    opp = db.execute(
        "SELECT id, title, deadline, registration_link FROM opportunities WHERE id = ?",
        (opp_id,),
    ).fetchone()
    if opp is None:
        flash("Opportunity not found.", "error")
        return redirect(url_for("explore"))

    if is_expired(opp["deadline"]):
        flash(f"Applications for \"{opp['title']}\" are closed because the deadline has passed.", "error")
        return redirect(request.referrer or url_for("opportunity_detail", opp_id=opp_id))

    reg_url = (opp["registration_link"] or "").strip()
    if not is_valid_registration_url(reg_url):
        flash("Registration link not available for this opportunity.", "error")
        return redirect(request.referrer or url_for("opportunity_detail", opp_id=opp_id))

    existing = db.execute(
        "SELECT id, status FROM applications WHERE student_id = ? AND opportunity_id = ?",
        (g.user["id"], opp_id),
    ).fetchone()
    if existing is None:
        try:
            cur = db.execute(
                "INSERT INTO applications (student_id, opportunity_id, status) VALUES (?, ?, 'Registration unverified')",
                (g.user["id"], opp_id),
            )
            reg_code = f"WU-{cur.lastrowid:05d}"
            db.execute(
                "UPDATE applications SET registration_code = ? WHERE id = ?",
                (reg_code, cur.lastrowid),
            )
            db.commit()
        except sqlite3.IntegrityError:
            pass

    # Redirect directly to the organizer's saved URL in a new browser tab with no personal data attached.
    return redirect(reg_url)


@app.route("/student/save/<int:opp_id>", methods=["POST"])
@student_required
def toggle_save_opportunity(opp_id):
    """Toggle saving or unsaving an opportunity for later."""
    db = get_db()
    opp = db.execute("SELECT id, title FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
    if opp is None:
        flash("Opportunity not found.", "error")
        return redirect(url_for("explore"))

    existing = db.execute(
        "SELECT id FROM saved_opportunities WHERE student_id = ? AND opportunity_id = ?",
        (g.user["id"], opp_id),
    ).fetchone()

    if existing:
        db.execute("DELETE FROM saved_opportunities WHERE id = ?", (existing["id"],))
        db.commit()
        flash(f"Removed \"{opp['title']}\" from Saved Opportunities.", "info")
    else:
        db.execute(
            "INSERT INTO saved_opportunities (student_id, opportunity_id) VALUES (?, ?)",
            (g.user["id"], opp_id),
        )
        db.commit()
        flash(f"Saved \"{opp['title']}\" for later!", "success")

    return redirect(request.referrer or url_for("opportunity_detail", opp_id=opp_id))


@app.route("/student/applications")
@student_required
def my_applications():
    """Display all opportunities the logged-in student has applied to."""
    db = get_db()
    rows = db.execute(
        """
        SELECT a.id AS application_id, a.status, a.applied_at, a.registration_code,
               o.*, u.organization_name AS owner_org_name,
               (SELECT COUNT(*) FROM applications a2 WHERE a2.opportunity_id = o.id) AS applicant_count
        FROM applications a
        JOIN opportunities o ON o.id = a.opportunity_id
        JOIN users u ON u.id = o.admin_id
        WHERE a.student_id = ?
        ORDER BY a.applied_at DESC, a.id DESC
        """,
        (g.user["id"],),
    ).fetchall()

    applications = []
    for row in rows:
        item = _enrich_opportunity(row, g.user["skills"])
        item["application_id"] = row["application_id"]
        item["status"] = row["status"]
        item["applied_at"] = row["applied_at"]
        item["registration_code"] = row["registration_code"]
        applications.append(item)

    status_counts = {
        "all": len(applications),
        "Unverified": sum(1 for a in applications if a["status"] == "Registration unverified"),
        "Confirmed": sum(
            1 for a in applications if a["status"] in ("Registration confirmed", "Accepted")
        ),
        "Pending": sum(1 for a in applications if a["status"] == "Pending"),
        "Accepted": sum(1 for a in applications if a["status"] == "Accepted"),
        "Rejected": sum(1 for a in applications if a["status"] == "Rejected"),
    }
    return render_template(
        "my_applications.html",
        applications=applications,
        status_counts=status_counts,
    )


@app.route("/student/saved")
@student_required
def saved_opportunities():
    """Display opportunities saved by the logged-in student."""
    db = get_db()
    applied_map, saved_set = _get_student_maps(db, g.user["id"])
    rows = db.execute(
        """
        SELECT o.*, u.organization_name AS owner_org_name,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id) AS applicant_count
        FROM saved_opportunities s
        JOIN opportunities o ON o.id = s.opportunity_id
        JOIN users u ON u.id = o.admin_id
        WHERE s.student_id = ?
        ORDER BY s.saved_at DESC, s.id DESC
        """,
        (g.user["id"],),
    ).fetchall()

    opportunities = [_enrich_opportunity(r, g.user["skills"], applied_map, saved_set) for r in rows]
    opportunities.sort(key=lambda o: (o["expired"], -o["match"]["percentage"], o["deadline"]))
    return render_template("saved_opportunities.html", opportunities=opportunities)


@app.route("/student/profile", methods=["GET", "POST"])
@student_required
def student_profile():
    """Allow students to view and update their profile, skills, and interests."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        college = request.form.get("college", "").strip()
        branch = request.form.get("branch", "").strip()
        grad_year_raw = request.form.get("graduation_year", "").strip()
        skills = normalize_skills_string(request.form.get("skills", ""))
        interests = request.form.get("interests", "").strip()

        errors = []
        if not name:
            errors.append("Full name cannot be empty.")
        if not college:
            errors.append("College name cannot be empty.")
        if not branch:
            errors.append("Branch cannot be empty.")

        grad_year = None
        try:
            grad_year = int(grad_year_raw)
            if grad_year < 2000 or grad_year > 2040:
                errors.append("Graduation year must be between 2000 and 2040.")
        except ValueError:
            errors.append("Please enter a valid graduation year.")

        if errors:
            for err in errors:
                flash(err, "error")
        else:
            db = get_db()
            db.execute(
                """
                UPDATE users
                SET name = ?, college = ?, branch = ?, graduation_year = ?, skills = ?, interests = ?
                WHERE id = ?
                """,
                (name, college, branch, grad_year, skills, interests, g.user["id"]),
            )
            db.commit()
            flash("Your student profile and skills have been updated! Match scores recalculated.", "success")
            return redirect(url_for("student_profile"))

    return render_template("student_profile.html", student=g.user, skills_list=parse_skills(g.user["skills"]))


# ---------------------------------------------------------------------------
# Admin (Organizer) pages
# ---------------------------------------------------------------------------

@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    """Organizer dashboard with summary stats, recent opportunities, and recent applicants."""
    db = get_db()
    admin_id = g.user["id"]
    opp_category = _allowed_category_for_admin(g.user)

    opp_rows = db.execute(
        """
        SELECT o.*,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id) AS applicant_count,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id AND a.status = 'Pending') AS pending_count
        FROM opportunities o
        WHERE o.admin_id = ?
        ORDER BY o.created_at DESC, o.id DESC
        """,
        (admin_id,),
    ).fetchall()

    my_opps = [_enrich_opportunity(r) for r in opp_rows]

    app_stats = db.execute(
        """
        SELECT
            COUNT(a.id) AS total,
            SUM(CASE WHEN a.status IN ('Accepted', 'Registration confirmed') THEN 1 ELSE 0 END) AS accepted,
            SUM(CASE WHEN a.status IN ('Pending', 'Registration unverified') THEN 1 ELSE 0 END) AS pending,
            SUM(CASE WHEN a.status = 'Rejected' THEN 1 ELSE 0 END) AS rejected
        FROM applications a
        JOIN opportunities o ON o.id = a.opportunity_id
        WHERE o.admin_id = ?
        """,
        (admin_id,),
    ).fetchone()

    record_rows = db.execute(
        """
        SELECT a.id AS application_id, a.status, a.applied_at, a.registration_code,
               u.id AS student_id, u.name AS student_name, u.college, u.branch,
               u.skills AS student_skills,
               o.id AS opp_id, o.title AS opp_title, o.required_skills
        FROM applications a
        JOIN opportunities o ON o.id = a.opportunity_id
        JOIN users u ON u.id = a.student_id
        WHERE o.admin_id = ?
        ORDER BY o.id DESC, a.applied_at DESC, a.id DESC
        """,
        (admin_id,),
    ).fetchall()

    groups_map = {}
    for r in record_rows:
        item = dict(r)
        item["skills_list"] = parse_skills(r["student_skills"])
        item["match"] = calculate_match(r["student_skills"], r["required_skills"])
        item["matching_lower"] = {s.lower() for s in item["match"]["matching_skills"]}
        group = groups_map.setdefault(
            r["opp_id"],
            {
                "opp_id": r["opp_id"],
                "opp_title": r["opp_title"],
                "records": [],
                "student_ids": set(),
            },
        )
        group["records"].append(item)
        group["student_ids"].add(r["student_id"])

    registration_groups = []
    for group in groups_map.values():
        group["unique_count"] = len(group["student_ids"])
        registration_groups.append(group)

    stats = {
        "total_opportunities": len(my_opps),
        "total_applications": app_stats["total"] or 0,
        "accepted_applications": app_stats["accepted"] or 0,
        "pending_applications": app_stats["pending"] or 0,
    }

    return render_template(
        "admin_dashboard.html",
        admin=g.user,
        opp_category=opp_category,
        stats=stats,
        opportunities=my_opps,
        registration_groups=registration_groups,
    )


def _validate_and_extract_opportunity_form(form, category):
    """Validate Post / Edit Opportunity form fields tailored to internship vs hackathon."""
    title = form.get("title", "").strip()
    org_name = form.get("organization_name", "").strip()
    description = form.get("description", "").strip()
    required_skills = normalize_skills_string(form.get("required_skills", ""))
    location = form.get("location", "").strip()
    mode = form.get("mode", "").strip()
    deadline = form.get("deadline", "").strip()
    stipend_or_prize = form.get("stipend_or_prize", "").strip()
    duration = form.get("duration", "").strip() if category == "internship" else None
    event_date = form.get("event_date", "").strip() if category == "hackathon" else None
    team_size = form.get("team_size", "").strip() if category == "hackathon" else None
    registration_link = form.get("registration_link", "").strip()

    errors = []
    label = "Internship title" if category == "internship" else "Hackathon name"
    org_label = "Company name" if category == "internship" else "College name"
    deadline_label = "Application deadline" if category == "internship" else "Registration deadline"

    if not title:
        errors.append(f"{label} is required.")
    if not org_name:
        errors.append(f"{org_label} is required.")
    if not description:
        errors.append("Description is required.")
    if not location:
        errors.append("Location is required.")

    allowed_modes = _allowed_modes_for_category(category)
    if mode not in allowed_modes:
        errors.append(f"Please select a valid mode ({' or '.join(allowed_modes)}).")

    if not is_valid_iso_date(deadline):
        errors.append(f"Please enter a valid {deadline_label.lower()}.")

    if not registration_link:
        errors.append("Registration URL is required.")
    elif not is_valid_registration_url(registration_link):
        errors.append("Registration URL must be a valid http:// or https:// link.")


    if category == "internship":
        if not duration:
            errors.append("Internship duration is required.")
        if not stipend_or_prize:
            errors.append("Stipend information is required.")
    else:
        if not is_valid_iso_date(event_date):
            errors.append("Please enter a valid hackathon event date.")
        elif is_valid_iso_date(deadline) and event_date < deadline:
            errors.append("Event date should be on or after the registration deadline.")
        if not stipend_or_prize:
            errors.append("Prize amount is required.")
        if not team_size:
            errors.append("Team size is required.")

    data = {
        "title": title,
        "organization_name": org_name,
        "description": description,
        "required_skills": required_skills,
        "location": location,
        "mode": mode,
        "deadline": deadline,
        "event_date": event_date,
        "duration": duration,
        "stipend_or_prize": stipend_or_prize,
        "team_size": team_size,
        "registration_link": registration_link,
    }
    return data, errors


@app.route("/admin/opportunities/new", methods=["GET", "POST"])
@admin_required
def create_opportunity():
    """Post a new internship (company manager) or hackathon (college organizer)."""
    category = _allowed_category_for_admin(g.user)
    allowed_modes = _allowed_modes_for_category(category)
    form_data = {
        "organization_name": g.user["organization_name"] or "",
        "mode": allowed_modes[0],
    }

    if request.method == "POST":
        data, errors = _validate_and_extract_opportunity_form(request.form, category)
        form_data = data
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "opportunity_form.html",
                mode="create",
                category=category,
                allowed_modes=allowed_modes,
                form_data=form_data,
                opp_id=None,
            )

        db = get_db()
        db.execute(
            """
            INSERT INTO opportunities (
                admin_id, title, category, organization_name, description,
                required_skills, location, mode, deadline, event_date,
                duration, stipend_or_prize, team_size, registration_link, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                g.user["id"],
                data["title"],
                category,
                data["organization_name"],
                data["description"],
                data["required_skills"],
                data["location"],
                data["mode"],
                data["deadline"],
                data["event_date"],
                data["duration"],
                data["stipend_or_prize"],
                data["team_size"],
                data["registration_link"],
            ),
        )
        db.commit()
        if is_expired(data["deadline"]):
            flash(
                f"\"{data['title']}\" has been saved to the database, but note that its deadline "
                f"({data['deadline']}) is before today ({date.today().isoformat()}), so it appears as Expired/Closed.",
                "warning",
            )
        else:
            flash(
                f"\"{data['title']}\" has been saved and is now live on the Explore Opportunities page!",
                "success",
            )
        return redirect(url_for("manage_opportunities"))

    return render_template(
        "opportunity_form.html",
        mode="create",
        category=category,
        allowed_modes=allowed_modes,
        form_data=form_data,
        opp_id=None,
    )


@app.route("/admin/opportunities/<int:opp_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_opportunity(opp_id):
    """Edit an existing opportunity owned by the logged-in organizer."""
    db = get_db()
    opp = db.execute("SELECT * FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
    if opp is None:
        abort(404)
    if opp["admin_id"] != g.user["id"]:
        flash("You can only edit opportunities that you created.", "error")
        return redirect(url_for("manage_opportunities"))

    category = opp["category"]
    allowed_modes = _allowed_modes_for_category(category)
    form_data = dict(opp)

    if request.method == "POST":
        data, errors = _validate_and_extract_opportunity_form(request.form, category)
        form_data = data
        if errors:
            for err in errors:
                flash(err, "error")
            return render_template(
                "opportunity_form.html",
                mode="edit",
                category=category,
                allowed_modes=allowed_modes,
                form_data=form_data,
                opp_id=opp_id,
            )

        db.execute(
            """
            UPDATE opportunities
            SET title = ?, organization_name = ?, description = ?, required_skills = ?,
                location = ?, mode = ?, deadline = ?, event_date = ?, duration = ?,
                stipend_or_prize = ?, team_size = ?, registration_link = ?
            WHERE id = ? AND admin_id = ?
            """,
            (
                data["title"],
                data["organization_name"],
                data["description"],
                data["required_skills"],
                data["location"],
                data["mode"],
                data["deadline"],
                data["event_date"],
                data["duration"],
                data["stipend_or_prize"],
                data["team_size"],
                data["registration_link"],
                opp_id,
                g.user["id"],
            ),
        )
        db.commit()
        if is_expired(data["deadline"]):
            flash(
                f"\"{data['title']}\" updated in the database. Note: deadline ({data['deadline']}) "
                f"is before today ({date.today().isoformat()}), so it is currently marked Expired/Closed.",
                "warning",
            )
        else:
            flash(f"\"{data['title']}\" has been updated.", "success")
        return redirect(url_for("manage_opportunities"))

    return render_template(
        "opportunity_form.html",
        mode="edit",
        category=category,
        allowed_modes=allowed_modes,
        form_data=form_data,
        opp_id=opp_id,
    )


@app.route("/admin/opportunities/<int:opp_id>/delete", methods=["POST"])
@admin_required
def delete_opportunity(opp_id):
    """Delete an opportunity owned by the logged-in organizer."""
    db = get_db()
    opp = db.execute("SELECT id, admin_id, title FROM opportunities WHERE id = ?", (opp_id,)).fetchone()
    if opp is None:
        flash("Opportunity not found.", "error")
        return redirect(url_for("manage_opportunities"))
    if opp["admin_id"] != g.user["id"]:
        flash("You can only delete opportunities that you created.", "error")
        return redirect(url_for("manage_opportunities"))

    db.execute("DELETE FROM opportunities WHERE id = ? AND admin_id = ?", (opp_id, g.user["id"]))
    db.commit()
    flash(f"Deleted \"{opp['title']}\".", "info")
    return redirect(url_for("manage_opportunities"))


@app.route("/admin/opportunities")
@admin_required
def manage_opportunities():
    """List and manage all opportunities posted by the logged-in organizer."""
    db = get_db()
    rows = db.execute(
        """
        SELECT o.*,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id) AS applicant_count,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id AND a.status = 'Pending') AS pending_count,
               (SELECT COUNT(*) FROM applications a WHERE a.opportunity_id = o.id AND a.status = 'Accepted') AS accepted_count
        FROM opportunities o
        WHERE o.admin_id = ?
        ORDER BY o.created_at DESC, o.id DESC
        """,
        (g.user["id"],),
    ).fetchall()

    opportunities = [_enrich_opportunity(r) for r in rows]
    return render_template(
        "manage_opportunities.html",
        opportunities=opportunities,
        opp_category=_allowed_category_for_admin(g.user),
    )


@app.route("/admin/applicants")
@app.route("/admin/opportunities/<int:opp_id>/applicants")
@admin_required
def view_applicants(opp_id=None):
    """View student applicants for all of the organizer's opportunities or a specific one."""
    db = get_db()
    selected_opp = None

    my_opps = db.execute(
        "SELECT id, title, category FROM opportunities WHERE admin_id = ? ORDER BY title ASC",
        (g.user["id"],),
    ).fetchall()

    if opp_id is not None:
        selected_opp = db.execute(
            "SELECT * FROM opportunities WHERE id = ?",
            (opp_id,),
        ).fetchone()
        if selected_opp is None:
            abort(404)
        if selected_opp["admin_id"] != g.user["id"]:
            flash("You can only view applicants for your own opportunities.", "error")
            return redirect(url_for("view_applicants"))

        rows = db.execute(
            """
            SELECT a.id AS application_id, a.status, a.applied_at, a.registration_code,
                   u.id AS student_id, u.name AS student_name, u.email AS student_email,
                   u.college, u.branch, u.graduation_year, u.skills AS student_skills, u.interests,
                   o.id AS opp_id, o.title AS opp_title, o.category, o.required_skills
            FROM applications a
            JOIN opportunities o ON o.id = a.opportunity_id
            JOIN users u ON u.id = a.student_id
            WHERE o.id = ? AND o.admin_id = ?
            ORDER BY a.applied_at DESC, a.id DESC
            """,
            (opp_id, g.user["id"]),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT a.id AS application_id, a.status, a.applied_at, a.registration_code,
                   u.id AS student_id, u.name AS student_name, u.email AS student_email,
                   u.college, u.branch, u.graduation_year, u.skills AS student_skills, u.interests,
                   o.id AS opp_id, o.title AS opp_title, o.category, o.required_skills
            FROM applications a
            JOIN opportunities o ON o.id = a.opportunity_id
            JOIN users u ON u.id = a.student_id
            WHERE o.admin_id = ?
            ORDER BY a.applied_at DESC, a.id DESC
            """,
            (g.user["id"],),
        ).fetchall()

    applicants = []
    for r in rows:
        item = dict(r)
        item["skills_list"] = parse_skills(r["student_skills"])
        item["match"] = calculate_match(r["student_skills"], r["required_skills"])
        item["matching_lower"] = {s.lower() for s in item["match"]["matching_skills"]}
        applicants.append(item)

    # Sort applicants by highest match percentage first
    applicants.sort(key=lambda a: (-a["match"]["percentage"], a["applied_at"]))

    return render_template(
        "view_applicants.html",
        applicants=applicants,
        my_opps=my_opps,
        selected_opp=selected_opp,
        unique_count=len({a["student_id"] for a in applicants}),
        valid_statuses=VALID_STATUSES,
    )


@app.route("/admin/applications/<int:app_id>/status", methods=["POST"])
@admin_required
def update_application_status(app_id):
    """Allow an organizer to update registration status on their own opportunities."""
    new_status = request.form.get("status", "").strip()
    if new_status not in VALID_STATUSES:
        flash("Invalid status value.", "error")
        return redirect(request.referrer or url_for("view_applicants"))

    db = get_db()
    row = db.execute(
        """
        SELECT a.id, a.opportunity_id, o.admin_id, u.name AS student_name, o.title AS opp_title
        FROM applications a
        JOIN opportunities o ON o.id = a.opportunity_id
        JOIN users u ON u.id = a.student_id
        WHERE a.id = ?
        """,
        (app_id,),
    ).fetchone()

    if row is None:
        flash("Application not found.", "error")
        return redirect(url_for("view_applicants"))

    if row["admin_id"] != g.user["id"]:
        flash("You can only update applications for your own opportunities.", "error")
        return redirect(url_for("view_applicants"))

    db.execute("UPDATE applications SET status = ? WHERE id = ?", (new_status, app_id))
    db.commit()

    flash(
        f"Updated {row['student_name']}'s record for \"{row['opp_title']}\" to {new_status}.",
        "success",
    )

    return redirect(request.referrer or url_for("view_applicants", opp_id=row["opportunity_id"]))


@app.route("/admin/profile", methods=["GET", "POST"])
@admin_required
def org_profile():
    """Allow organizers to update their name, organization name, and description."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        org_name = request.form.get("organization_name", "").strip()
        org_desc = request.form.get("organization_description", "").strip()

        errors = []
        if not name:
            errors.append("Contact person name cannot be empty.")
        if not org_name:
            errors.append("Organization name cannot be empty.")
        if not org_desc:
            errors.append("Organization description cannot be empty.")

        if errors:
            for err in errors:
                flash(err, "error")
        else:
            db = get_db()
            db.execute(
                """
                UPDATE users
                SET name = ?, organization_name = ?, organization_description = ?
                WHERE id = ?
                """,
                (name, org_name, org_desc, g.user["id"]),
            )
            db.commit()
            flash("Organization profile updated successfully!", "success")
            return redirect(url_for("org_profile"))

    return render_template("org_profile.html", admin=g.user)


# ---------------------------------------------------------------------------
# Error pages
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(debug=debug_mode, host="127.0.0.1", port=5000)
