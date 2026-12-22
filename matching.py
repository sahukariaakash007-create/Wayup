"""
matching.py - Simple rule-based skill matching algorithm for WayUp.

No AI, no machine learning, no external APIs.
Formula:
    Match percentage = (Number of matching skills / Total required skills) * 100
"""


def parse_skills(skill_text):
    """
    Convert a comma-separated skill string into a deduplicated list of clean names.
    Preserves the first-seen display casing while matching case-insensitively.
    """
    if not skill_text:
        return []

    seen = set()
    skills = []
    for raw in str(skill_text).split(","):
        cleaned = " ".join(raw.strip().split())
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            skills.append(cleaned)
    return skills


def normalize_skills_string(skill_text):
    """Return a clean, comma-separated skill string for database storage."""
    return ", ".join(parse_skills(skill_text))


def format_percentage(value):
    """Format a match percentage cleanly (e.g., 66.67, 100, 50)."""
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return f"{int(rounded)}"
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def calculate_match(student_skills_text, required_skills_text):
    """
    Compare a student's skills against an opportunity's required skills.

    Returns a dictionary containing:
        - percentage (float): 0.0 to 100.0 (rounded to 2 decimal places)
        - percentage_display (str): formatted string without trailing zeros
        - matching_skills (list[str]): required skills present in student profile
        - missing_skills (list[str]): required skills absent from student profile
        - required_skills (list[str]): normalized list of opportunity's required skills
        - no_requirements (bool): True if the opportunity lists no required skills
    """
    student_skills = parse_skills(student_skills_text)
    required_skills = parse_skills(required_skills_text)

    if not required_skills:
        return {
            "percentage": 100.0,
            "percentage_display": "100",
            "matching_skills": [],
            "missing_skills": [],
            "required_skills": [],
            "no_requirements": True,
        }

    student_lookup = {skill.lower() for skill in student_skills}
    matching = []
    missing = []

    for skill in required_skills:
        if skill.lower() in student_lookup:
            matching.append(skill)
        else:
            missing.append(skill)

    raw_percentage = (len(matching) / len(required_skills)) * 100.0
    percentage = round(raw_percentage, 2)

    return {
        "percentage": percentage,
        "percentage_display": format_percentage(percentage),
        "matching_skills": matching,
        "missing_skills": missing,
        "required_skills": required_skills,
        "no_requirements": False,
    }
