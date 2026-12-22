# WayUp – Intelligent Student Opportunity Discovery

> **Discover. Match. Grow.**

WayUp is a beginner-friendly, responsive web platform built for college hackathons that connects **students** with **company managers** offering internships and **college organizers** conducting hackathons.

It uses a transparent, rule-based Python skill matching algorithm — **no React, Node.js, MongoDB, external AI APIs, machine learning models, or paid services**.

---

## Tech Stack

- **Frontend:** HTML5, CSS3, Vanilla JavaScript, inline SVG icons
- **Backend:** Python 3, Flask, Werkzeug (password hashing)
- **Database:** SQLite (`wayup.db`, auto-created and seeded on first run)

---

## Features

### Student Role
- Register and log in with hashed passwords and Flask sessions
- Create and update student profile (college, branch, graduation year, skills, interests)
- Explore hackathons and internships on one unified page
- Search by keyword and filter by **category**, **skill**, **mode** (Online/Offline/Remote/On-site), and hide expired opportunities
- See personalized **match percentages** with progress bars, matching skills, and missing skills
- Apply to active opportunities (blocks duplicates and expired deadlines)
- Save/unsave opportunities for later
- Track application status (`Pending`, `Accepted`, `Rejected`) in **My Applications**

### Admin (Organizer) Role
- Supports two organizer types selected at registration:
  - **Company Manager** — posts and manages **Internships**
  - **College Organizer** — posts and manages **Hackathons**
- Organization profile management
- Create, edit, and delete **only their own** opportunities
- View applicants ranked by highest skill match percentage, along with their college, branch, skills, and missing skills
- Update application statuses (`Pending`, `Accepted`, `Rejected`) — immediately reflected on the student's **My Applications** page

> **Security Note:** For hackathon demonstration purposes, organizer accounts receive immediate access upon registration and demo admin accounts are preconfigured. In a production deployment, admin accounts must undergo verification before being allowed to publish opportunities.

---

## Skill Matching Algorithm

Implemented in [`matching.py`](matching.py) with case-insensitive normalization and deduplication:

```
Match Percentage = (Number of matching skills / Total required skills) × 100
```

**Example:**
- Student skills: `Python, HTML, CSS`
- Opportunity required skills: `Python, HTML, JavaScript`
- Matching skills: `Python, HTML`
- Missing skills: `JavaScript`
- Match percentage: **`66.67%`**

Opportunities with no required skills gracefully return `100%` match and display a *"No specific skills required"* badge.

---

## Database Schema (SQLite)

Defined in [`database.py`](database.py) with `PRAGMA foreign_keys = ON` and parameterized SQL queries everywhere:

1. **`users`** — Students, Company Managers, and College Organizers (`id`, `name`, `email`, `password_hash`, `role`, `organizer_type`, `organization_name`, `organization_description`, `college`, `branch`, `graduation_year`, `skills`, `interests`)
2. **`opportunities`** — Internships and hackathons (`id`, `admin_id`, `title`, `category`, `organization_name`, `description`, `required_skills`, `location`, `mode`, `deadline`, `event_date`, `duration`, `stipend_or_prize`, `team_size`, `is_demo`)
3. **`applications`** — Unique `(student_id, opportunity_id)` applications with `status` and `applied_at`
4. **`saved_opportunities`** — Unique `(student_id, opportunity_id)` bookmarks

---

## Project Structure

```
wayup-flask/
├── app.py                   # Flask app, routes, RBAC, CSRF checks
├── database.py              # SQLite schema initialization & demo data seeding
├── matching.py              # Rule-based skill matching engine
├── requirements.txt         # Python dependencies
├── README.md                # Setup guide & demo credentials
├── static/
│   ├── css/style.css        # Responsive blue, purple & white theme
│   └── js/main.js           # Role tabs, autofill, mobile menu, confirmations
└── templates/
    ├── base.html            # Shared header, logo, flash messages, footer
    ├── _opportunity_card.html
    ├── index.html
    ├── login.html
    ├── register.html
    ├── student_dashboard.html
    ├── explore.html
    ├── opportunity_detail.html
    ├── my_applications.html
    ├── saved_opportunities.html
    ├── student_profile.html
    ├── admin_dashboard.html
    ├── opportunity_form.html
    ├── manage_opportunities.html
    ├── view_applicants.html
    ├── org_profile.html
    └── 404.html
```

---

## Installation & Running Locally

### 1. Open the project folder
```powershell
cd C:\Users\sahuk\.gemini\antigravity\scratch\wayup-flask
```

### 2. Activate the virtual environment (or create one)
If `.venv` already exists (PowerShell):
```powershell
.\.venv\Scripts\Activate.ps1
```
Or create a fresh environment and install dependencies:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Run the Flask app
```powershell
python app.py
```

### 4. Open in your browser
Visit **http://127.0.0.1:5000**

To reset the database back to the fresh seeded demo state, stop the server, delete `wayup.db`, and run `python app.py` again.

---

## Confirmation Emails (SMTP) & Google Form Responses Setup

WayUp sends a confirmation email **only after** the owning admin manually clicks **Confirm Registration** — and **only** to the email address submitted in the organizer's Google Form (never automatically falling back to the student's WayUp login email).

### 1. Configure SMTP environment variables (PowerShell)

Never hardcode credentials or commit them to source control. Set them in your terminal before starting Flask:

```powershell
$env:SMTP_HOST="smtp.gmail.com"
$env:SMTP_PORT="587"
$env:SMTP_USERNAME="your-account@gmail.com"
$env:SMTP_PASSWORD="your-16-char-app-password"
$env:SMTP_FROM_EMAIL="your-account@gmail.com"
$env:SMTP_USE_TLS="1"
python app.py
```

- For Gmail, enable 2-Step Verification and generate an **App Password** (do not use your normal account password).
- Port `465` uses implicit SSL (`SMTP_SSL`); port `587` uses `STARTTLS` when `SMTP_USE_TLS=1`.
- If SMTP is not configured or delivery fails, the registration stays **Registration confirmed**, the email status is recorded as **Failed** with the reason, and a **Retry Email** button appears for the owning admin.

### 2. Set up Google Cloud Service Account (for private Google Sheets API access)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create or select a project (e.g., `wayup-sheets`).
2. Open **APIs & Services → Library**, search for **Google Sheets API**, and click **Enable**.
3. Open **IAM & Admin → Service Accounts → Create Service Account** (e.g., `wayup-sheets-reader`). Click **Done**.
4. Click the new service account → **Keys → Add Key → Create new key → JSON** → download the key file.
5. Save the JSON file **outside** the project/Git repository (for example, `C:\Users\YourName\secrets\wayup-sheets-key.json`). Never commit it to Git — `.gitignore` already excludes key files.
6. Copy the `client_email` inside that JSON file (looks like `wayup-sheets-reader@your-project.iam.gserviceaccount.com`).
7. Open your Google Form's linked **Google Spreadsheet → Share** → add that `client_email` as **Viewer** (uncheck "Notify people").
8. Set the backend environment variable in PowerShell before running Flask:

```powershell
$env:GOOGLE_SERVICE_ACCOUNT_FILE="C:\Users\YourName\secrets\wayup-sheets-key.json"
```

### 3. Connect your spreadsheet & match students

1. Add a **Registration ID** short-answer question to your Google Form (students see their unique ID, e.g., `WU-00011`, in **My Applications** and on the opportunity page after clicking **Apply**).
2. In WayUp, open **Registration Records → [Your Opportunity]**.
3. Paste your **Google Spreadsheet URL**, enter the exact **Worksheet Name** (usually `Form Responses 1`), and click **Connect Google Sheet**.
4. Select which spreadsheet columns correspond to **Email Address**, **Student Name**, and **Registration ID**, then click **Save Mapping** or **Sync Responses**.
5. Responses are matched automatically **by Registration ID only** (never by student name alone). Responses without a matching ID appear under **Responses Flagged for Manual Match** so you can match them explicitly.
6. After matching an already-confirmed registration, click **Send Confirmation Email** to send the confirmation email immediately. *(CSV export upload is also available as an alternative.)*

---

## Demo Login Credentials (Faculty Presentation)

No inbuilt internships or hackathons are pre-seeded — only opportunities posted by admins are stored and displayed. The login accounts below are available for quick testing, and you can also register your own student or organizer accounts:

### Students (3 accounts)
| Name | Email | Password | Skills |
| --- | --- | --- | --- |
| Aarav Sharma | `aarav@student.edu` | `student123` | Python, HTML, CSS, Flask, SQL |
| Priya Nair | `priya@student.edu` | `student123` | JavaScript, HTML, CSS, UI/UX, Figma |
| Rohan Verma | `rohan@student.edu` | `student123` | Python, SQL, Data Analysis, Pandas, Excel, C++ |

### Company Managers (2 accounts — post Internships)
| Organization | Contact Name | Email | Password |
| --- | --- | --- | --- |
| TechNova Solutions | Ananya Mehta | `hr@technova.com` | `admin123` |
| CloudPulse Labs | Vikram Kapoor | `talent@cloudpulse.io` | `admin123` |

### College Organizers (2 accounts — post Hackathons)
| Organization | Contact Name | Email | Password |
| --- | --- | --- | --- |
| MIT Tech Institute | Dr. Sneha Kulkarni | `events@mitpune.edu` | `admin123` |
| Greenfield Engineering College | Prof. Rajesh Iyer | `hacks@greenfield.edu` | `admin123` |

> **Tip:** On the Login page, switch between **Student Login** and **Admin Login** and click any demo credential button to autofill it during your presentation!
