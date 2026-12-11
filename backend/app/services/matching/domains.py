"""Job domains: what titles/skills/search queries each preference domain means."""
from __future__ import annotations

DOMAINS: dict[str, dict] = {
    "Java Backend": {
        "titles": ["java developer", "java engineer", "java backend", "backend engineer", "backend developer", "back end", "back-end", "software engineer", "software developer", "sde", "j2ee", "server side", "api developer"],
        "skills": ["Java", "Spring Boot", "Microservices", "REST APIs", "SQL", "Hibernate"],
        "queries": ["Java Developer", "Backend Engineer", "Java Backend"],
        "negative": ["javascript only"],
    },
    "Spring Boot": {
        "titles": ["spring boot", "java developer", "java spring", "backend developer", "microservices developer"],
        "skills": ["Spring Boot", "Java", "Microservices", "REST APIs"],
        "queries": ["Spring Boot Developer", "Java Spring Boot"],
    },
    "Software Development Engineer": {
        "titles": ["sde", "software development engineer", "software engineer", "software developer", "programmer", "graduate engineer trainee", "associate software engineer", "member of technical staff", "mts", "software engineer trainee", "application developer", "software trainee"],
        "skills": ["Data Structures", "Algorithms", "OOP", "Java", "Python", "C++"],
        "queries": ["Software Engineer", "SDE", "Software Developer"],
    },
    "Full-stack Development": {
        "titles": ["full stack", "fullstack", "full-stack", "mern", "mean stack", "web developer", "software engineer"],
        "skills": ["React", "Node.js", "JavaScript", "REST APIs", "SQL", "MongoDB"],
        "queries": ["Full Stack Developer", "MERN Developer", "Web Developer"],
    },
    "Frontend Development": {
        "titles": ["frontend", "front end", "front-end", "react developer", "ui developer", "angular developer", "web developer"],
        "skills": ["React", "JavaScript", "TypeScript", "HTML", "CSS"],
        "queries": ["Frontend Developer", "React Developer"],
    },
    "Data Science & ML": {
        "titles": ["data scientist", "machine learning", "ml engineer", "ai engineer", "data analyst", "nlp", "computer vision", "deep learning", "applied scientist", "genai"],
        "skills": ["Python", "Machine Learning", "Pandas", "SQL", "Deep Learning", "scikit-learn"],
        "queries": ["Data Scientist", "Machine Learning Engineer", "Data Analyst"],
    },
    "DevOps & Cloud": {
        "titles": ["devops", "site reliability", "sre", "cloud engineer", "platform engineer", "infrastructure engineer"],
        "skills": ["Docker", "Kubernetes", "AWS", "CI/CD", "Linux", "Terraform"],
        "queries": ["DevOps Engineer", "Cloud Engineer", "SRE"],
    },
    "QA & Testing": {
        "titles": ["qa", "quality assurance", "test engineer", "sdet", "automation tester", "software tester"],
        "skills": ["Selenium", "Automation Testing", "Java", "API Testing", "Manual Testing"],
        "queries": ["QA Engineer", "SDET", "Automation Tester"],
    },
    "Mobile Development": {
        "titles": ["android", "ios", "mobile developer", "flutter", "react native"],
        "skills": ["Android", "Kotlin", "Flutter", "Swift", "React Native"],
        "queries": ["Android Developer", "Flutter Developer"],
    },
    "HR": {
        "titles": ["hr ", "hr-", "human resource", "human resources", "talent acquisition", "recruiter", "recruitment", "hr executive", "hr generalist", "hr intern", "people operations", "hrbp", "hr business partner", "people partner", "hr associate", "hr coordinator", "hr trainee", "talent partner", "hr operations", "l&d", "learning and development", "employee engagement"],
        "skills": ["Recruitment", "Talent Acquisition", "Onboarding", "Employee Engagement", "HR Operations", "Communication Skills", "MS Office"],
        "queries": ["HR Executive", "HR Intern", "Talent Acquisition", "Recruiter", "HR Generalist"],
    },
    "HR Psychologist": {
        "titles": ["organizational psychologist", "organisational psychologist", "industrial psychologist", "i/o psychologist", "hr psychologist", "occupational psychologist", "assessment psychologist", "psychometrician", "psychometric", "assessment consultant", "employee wellbeing", "employee wellness", "wellbeing", "behavioral scientist", "behavioural scientist", "people analytics", "organization development", "organisational development"],
        "skills": ["Organizational Psychology", "Psychological Assessment", "Psychometrics", "Employee Wellbeing", "Talent Management", "Organizational Development"],
        "queries": ["Organizational Psychologist", "Psychometrician", "Assessment Psychologist", "Employee Wellbeing"],
    },
    "Counselling": {
        "titles": ["counsellor", "counselor", "counselling", "counseling", "psychologist", "therapist", "mental health", "school counsellor", "career counsellor", "psychotherapist", "clinical psychologist", "wellness coach", "psychology intern", "rehabilitation psychologist", "student counsellor"],
        "skills": ["Counselling", "Active Listening", "Cognitive Behavioral Therapy", "Mental Health", "Psychological Assessment", "Case History Taking"],
        "queries": ["Counselling Psychologist", "Counsellor", "Psychologist", "Mental Health Counsellor", "Psychology Intern"],
    },
    "Business & Operations": {
        "titles": ["business analyst", "operations", "product analyst", "associate product manager", "apm", "consultant", "analyst"],
        "skills": ["Excel", "SQL", "Business Analysis", "Communication Skills"],
        "queries": ["Business Analyst", "Product Analyst", "Associate Product Manager"],
    },
}


def domain_def(name: str) -> dict:
    if name in DOMAINS:
        return DOMAINS[name]
    low = name.lower()
    for k, v in DOMAINS.items():
        if k.lower() == low:
            return v
    # custom domain: treat its words as a title keyword and a search query
    return {"titles": [low], "skills": [], "queries": [name]}


def search_queries(config: dict, max_queries: int = 6) -> list[str]:
    if config.get("search_queries"):
        return [q for q in config["search_queries"] if q][:max_queries]
    qs: list[str] = []
    domains = config.get("domains") or []
    for d in domains:
        qs.extend(domain_def(d)["queries"][:2])
    qs.extend(config.get("titles") or [])
    qs.extend((config.get("keywords") or [])[:2])
    types = config.get("job_types") or []
    if types == ["internship"]:
        qs = [q if "intern" in q.lower() else f"{q} Intern" for q in qs]
    out = list(dict.fromkeys(q.strip() for q in qs if q and q.strip()))
    return out[:max_queries] or ["Software Engineer"]
