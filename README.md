# WayUp

WayUp is a student opportunity discovery web application built with Python, Flask, and SQLite. It connects college students with internships posted by company managers and hackathons posted by college organizers, using a rule-based skill matching percentage.

---

## Tech Stack

- **Frontend:** HTML5, CSS3, JavaScript
- **Backend:** Python 3, Flask, Werkzeug
- **Database:** SQLite (`wayup.db`)

---

## Features

### For Students
- Register and log in with a student account
- Create and update a student profile (college, branch, graduation year, skills, and interests)
- Browse internships and hackathons on the **Explore Opportunities** page
- Search by keyword and filter by category, required skill, mode (`Remote`, `On-site`, `Online`, `Offline`), and open deadlines
- View skill match percentages, matching skills, and missing skills on each listing
- Click **Apply** to record the application with a registration ID and open the organizer's registration link in a new tab
- Save or remove bookmarked opportunities on **Saved Opportunities**
- Check application statuses (`Registration unverified`, `Registration confirmed`, `Pending`, `Accepted`, `Rejected`) on **My Applications**

### For Organizers (Admins)
- Register and log in as a **Company Manager** (posts internships) or **College Organizer** (posts hackathons)
- Update organization name and description on **Organization Profile**
- Create, edit, and delete listings posted by their own account, including an external registration URL
- View students who applied to their listings, ranked by skill match percentage
- Update student registration and application statuses directly from the dashboard or **View Applicants**

---

## Skill Matching

Implemented in [`matching.py`](matching.py):

```text
Match Percentage = (Number of matching skills / Total required skills) × 100
```

Skills are compared case-insensitively after removing duplicates. Listings with no required skills show a `100%` match.

---

## Database Structure

Defined in [`database.py`](database.py) using SQLite (`wayup.db`):

- `users` — Student and organizer accounts, hashed passwords, academic details, skills, and organization details
- `opportunities` — Internship and hackathon listings with deadlines, modes, required skills, and registration URLs
- `applications` — Student application records linked to opportunities, including registration ID (`WU-XXXXX`) and status
- `saved_opportunities` — Bookmarked opportunities per student

You can inspect the current database contents from the terminal with:

```powershell
python view_db.py
```

---

## Project Structure

```text
wayup-flask/
├── app.py                  # Flask routes, authentication, and application logic
├── database.py             # SQLite table setup and connection helpers
├── matching.py             # Skill matching calculation
├── view_db.py              # CLI helper to inspect database tables
├── requirements.txt        # Python dependencies (Flask, Werkzeug)
├── README.md               # Project documentation
├── static/
│   ├── css/style.css       # Application stylesheet
│   └── js/main.js          # Navigation, role tabs, validation, and form helpers
└── templates/              # Jinja2 HTML templates
```

---


## Running Locally

### 1. Open the project folder

Open the project folder in VS Code, or navigate to it in PowerShell:

```powershell
cd "C:\Users\sahuk\OneDrive\Documents\Wayup"
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Run the application

```bash
python app.py
```

### 6. Open the website

Visit http://127.0.0.1:5000 and register as a student or organizer.