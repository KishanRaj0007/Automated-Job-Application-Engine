"""Defaults for new users' job profiles (all editable in Preferences)."""


def default_job_profile() -> dict:
    return {
        "job_types": ["full_time", "internship", "trainee"],
        "experience": {"preset": "fresher", "min": 0, "max": 1},
        "compensation": {"mode": "any", "min_amount": 0, "period": "month", "currency": "INR"},
        "workplace": ["remote", "hybrid", "onsite"],
        "international": False,
        "cities": [],
        "countries": ["India"],
        "domains": ["Software Development Engineer"],
        "custom_domains": [],
        "keywords": [],
        "exclude_keywords": ["senior", "sr.", "staff", "principal", "director", "head of", "vice president", "architect"],
        "required_skills": [],
        "preferred_skills": [],
        "titles": [],
        "companies_preferred": [],
        "companies_excluded": [],
        "company_types": [],
        "visa_sponsorship": False,
        "education": {"grad_year": None, "degree": "", "branch": "", "cgpa": None, "backlogs": 0},
        "deadline_within_days": None,
        "freshness_days": 21,
        "min_score": 45,
    }
