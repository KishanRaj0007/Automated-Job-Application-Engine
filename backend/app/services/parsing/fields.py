"""Heuristics that recognise resume field values (dates, locations, roles …)."""
from __future__ import annotations

import re
from datetime import date

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_RX = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_PRESENT_RX = r"(?:present|current|now|ongoing|till date|today|expected)"
DATE_TOKEN_RX = re.compile(
    rf"(?:{_MONTH_RX}\s*,?\s*(?:19|20)\d{{2}}|(?:0?[1-9]|1[0-2])[/\-.](?:19|20)\d{{2}}|(?:19|20)\d{{2}}[/\-.](?:0?[1-9]|1[0-2])|(?<!\d)(?:19|20)\d{{2}}(?!\d)|{_PRESENT_RX})",
    re.I,
)

ROLE_WORDS = re.compile(
    r"\b(engineer|developer|intern|internship|trainee|analyst|assistant|associate|manager|lead|consultant|"
    r"researcher|scientist|architect|designer|administrator|specialist|executive|officer|coordinator|volunteer|"
    r"member|head|president|secretary|founder|co-?founder|mentor|tutor|teacher|instructor|counsel+or|psychologist|"
    r"therapist|recruiter|generalist|representative|apprentice|fellow|ambassador|sde|swe|programmer|tester|"
    r"student|captain|organizer|organiser|director|technician|writer|editor)\b",
    re.I,
)
DEGREE_WORDS = re.compile(
    r"\b(b\.?\s?tech|m\.?\s?tech|b\.?\s?e\.?|m\.?\s?e\.?|b\.?\s?sc|m\.?\s?sc|b\.?\s?a\.?|m\.?\s?a\.?|bca|mca|bba|mba|"
    r"b\.?\s?com|m\.?\s?com|ph\.?\s?d|bachelor|master|doctor|diploma|associate'?s|high school|secondary|"
    r"higher secondary|class\s*(?:x|xii|10|12)(?:th)?|(?:10|12)th|ssc|hsc|cbse|icse|isc|pgdm|pg diploma|"
    r"post ?graduate|under ?graduate|degree|minor in|major in|b\.?\s?des|m\.?\s?phil|llb|bpharm|mbbs)\b",
    re.I,
)
INSTITUTION_WORDS = re.compile(r"\b(university|college|institute|school|academy|iit|nit|iiit|bits|vidyalaya|vidyapeeth|polytechnic)\b", re.I)
URL_RX = re.compile(r"(https?://\S+|www\.\S+|\b[\w-]+\.(?:com|in|io|dev|org|net|me|app|ai|co)(?:/\S*)?)", re.I)
EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RX = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,5}")
CGPA_RX = re.compile(r"(?:c\.?g\.?p\.?a|g\.?p\.?a|cpi|sgpa)\s*(?:[:\-–]|of|is)?\s*(\d{1,2}(?:\.\d{1,3})?)\s*(?:/\s*(10|4|5)(?:\.0+)?)?", re.I)
PERCENT_RX = re.compile(r"(\d{2}(?:\.\d{1,2})?)\s*%")

KNOWN_PLACES = {
    "remote", "hybrid", "onsite", "on-site", "india", "usa", "united states", "uk", "united kingdom", "germany",
    "canada", "singapore", "dubai", "uae", "australia", "netherlands", "ireland", "france", "japan",
    "bangalore", "bengaluru", "mumbai", "delhi", "new delhi", "gurgaon", "gurugram", "noida", "hyderabad", "pune",
    "chennai", "kolkata", "ahmedabad", "jaipur", "chandigarh", "indore", "kochi", "trivandrum", "thiruvananthapuram",
    "coimbatore", "lucknow", "bhubaneswar", "nagpur", "mysore", "mysuru", "vizag", "visakhapatnam", "surat",
    "vadodara", "patna", "bhopal", "ranchi", "dehradun", "goa", "mohali", "warangal", "vellore", "manipal",
    "kharagpur", "roorkee", "kanpur", "guwahati", "varanasi", "allahabad", "prayagraj", "trichy", "tiruchirappalli",
    "surathkal", "bangalore urban", "navi mumbai", "thane", "greater noida", "faridabad", "ghaziabad",
}


def is_date_text(s: str) -> bool:
    t = (s or "").strip()
    if not t or len(t) > 60:
        return False
    tokens = DATE_TOKEN_RX.findall(t)
    if not tokens:
        return False
    rest = DATE_TOKEN_RX.sub("", t)
    rest = re.sub(r"[\s\-–—to,.()/|]+", "", rest, flags=re.I)
    return len(rest) <= 6


def is_location_text(s: str) -> bool:
    t = (s or "").strip().strip(".")
    if not t or len(t) > 60 or any(ch.isdigit() for ch in t):
        return False
    low = t.lower()
    parts = [p.strip() for p in re.split(r"[,/|]", low) if p.strip()]
    if any(p in KNOWN_PLACES for p in parts) or low in KNOWN_PLACES:
        return True
    if re.fullmatch(r"[A-Z][A-Za-z.' -]+,\s*[A-Z]{2}", t) and len(t.split()) <= 5:
        return not ROLE_WORDS.search(t)  # "College Station, TX"
    if re.fullmatch(r"[A-Z][A-Za-z.' -]+,\s*[A-Z][A-Za-z.' -]+", t) and len(t.split()) <= 5:
        return not ROLE_WORDS.search(t) and not INSTITUTION_WORDS.search(t)
    return False


def is_url_text(s: str) -> bool:
    t = (s or "").strip()
    return bool(t) and " " not in t and bool(URL_RX.fullmatch(t))


def looks_like_role(s: str) -> bool:
    return bool(ROLE_WORDS.search(s or ""))


def looks_like_degree(s: str) -> bool:
    return bool(DEGREE_WORDS.search(s or ""))


def looks_like_institution(s: str) -> bool:
    return bool(INSTITUTION_WORDS.search(s or ""))


def parse_month_year(token: str) -> str:
    """'Aug. 2018' -> '2018-08'; '2021' -> '2021'; 'Present' -> 'Present'."""
    t = token.strip().lower().strip(".")
    if re.fullmatch(_PRESENT_RX, t, re.I):
        return "Present"
    m = re.match(rf"({_MONTH_RX})\s*,?\s*((?:19|20)\d{{2}})", t, re.I)
    if m:
        mon = MONTHS.get(m.group(1).strip(".").lower()[:4].rstrip("."), None) or MONTHS.get(m.group(1).strip(".").lower()[:3])
        return f"{m.group(2)}-{mon:02d}" if mon else m.group(2)
    m = re.match(r"(0?[1-9]|1[0-2])[/\-.]((?:19|20)\d{2})", t)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = re.match(r"((?:19|20)\d{2})[/\-.](0?[1-9]|1[0-2])", t)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = re.search(r"(?:19|20)\d{2}", t)
    return m.group(0) if m else ""


def split_date_range(text: str) -> tuple[str, str]:
    toks = DATE_TOKEN_RX.findall(text or "")
    if not toks:
        return "", ""
    start = parse_month_year(toks[0])
    end = parse_month_year(toks[1]) if len(toks) > 1 else ""
    if len(toks) == 1 and re.search(r"expected|graduat", text or "", re.I):
        return "", start
    return start, end


def ym_to_date(ym: str, end: bool = False) -> date | None:
    if not ym:
        return None
    if ym == "Present":
        return date.today()
    m = re.match(r"(\d{4})(?:-(\d{2}))?", ym)
    if not m:
        return None
    y = int(m.group(1))
    mo = int(m.group(2)) if m.group(2) else (12 if end else 1)
    return date(y, mo, 28 if end else 1)


def months_between(start: str, end: str) -> int:
    a, b = ym_to_date(start), ym_to_date(end or "Present", end=True)
    if not a or not b or b < a:
        return 0
    return (b.year - a.year) * 12 + (b.month - a.month) + 1


def extract_cgpa(text: str) -> tuple[float | None, float | None]:
    m = CGPA_RX.search(text or "")
    if m:
        val = float(m.group(1))
        scale = float(m.group(2)) if m.group(2) else (10.0 if val > 4.5 else 4.0)
        if val <= scale:
            return val, scale
    return None, None


def extract_percentage(text: str) -> float | None:
    m = PERCENT_RX.search(text or "")
    if m:
        v = float(m.group(1))
        if 30 <= v <= 100:
            return v
    return None


BRANCH_PATTERNS = [
    ("Computer Science and Engineering", r"computer science|\bcse\b|\bcs\b|computer engineering|\bcomp\.? sci"),
    ("Information Technology", r"information technology|\bit\b(?! (?:company|services))"),
    ("Electronics and Communication Engineering", r"electronics (?:and|&) communication|\bece\b|\bec\b"),
    ("Electrical and Electronics Engineering", r"electrical (?:and|&) electronics|\beee\b"),
    ("Electrical Engineering", r"electrical engineering|\bee\b"),
    ("Electronics Engineering", r"electronics(?: engineering)?|\bentc\b|electronics (?:and|&) telecommunication"),
    ("Mechanical Engineering", r"mechanical|\bme\b(?=\W)"),
    ("Civil Engineering", r"\bcivil\b"),
    ("Chemical Engineering", r"chemical"),
    ("Artificial Intelligence and Data Science", r"artificial intelligence|\bai\s*(?:&|and)\s*(?:ds|ml)|data science|machine learning"),
    ("Biotechnology", r"biotech"),
    ("Instrumentation Engineering", r"instrumentation"),
    ("Production / Industrial Engineering", r"production|industrial engineering"),
    ("Aerospace Engineering", r"aerospace|aeronautical"),
    ("Metallurgy", r"metallurg"),
    ("Psychology", r"psychology"),
    ("Human Resource Management", r"human resource|\bhrm\b|\bhr\b"),
    ("Commerce", r"commerce"),
    ("Mathematics", r"mathematics|\bmaths?\b"),
    ("Physics", r"physics"),
]


def extract_branch(text: str) -> str:
    t = (text or "").lower()
    for name, pat in BRANCH_PATTERNS:
        if re.search(pat, t):
            return name
    return ""


def normalize_degree(text: str) -> str:
    t = (text or "").lower()
    table = [
        ("B.Tech", r"b\.?\s?tech|bachelor of technology"),
        ("B.E.", r"\bb\.?\s?e\b\.?|bachelor of engineering"),
        ("M.Tech", r"m\.?\s?tech|master of technology"),
        ("M.E.", r"\bm\.?\s?e\b\.?(?!\w)|master of engineering"),
        ("MCA", r"\bmca\b|master of computer application"),
        ("BCA", r"\bbca\b|bachelor of computer application"),
        ("MBA", r"\bmba\b|master of business administration|\bpgdm\b"),
        ("BBA", r"\bbba\b|bachelor of business administration"),
        ("M.Sc", r"m\.?\s?sc|master of science"),
        ("B.Sc", r"b\.?\s?sc|bachelor of science"),
        ("M.A.", r"\bm\.?\s?a\b\.?|master of arts"),
        ("B.A.", r"\bb\.?\s?a\b\.?|bachelor of arts"),
        ("B.Com", r"b\.?\s?com|bachelor of commerce"),
        ("M.Com", r"m\.?\s?com|master of commerce"),
        ("M.Phil", r"m\.?\s?phil"),
        ("Ph.D", r"ph\.?\s?d|doctor of philosophy"),
        ("Diploma", r"diploma"),
        ("Class XII", r"class\s*xii|12th|\bhsc\b|higher secondary|\bisc\b|senior secondary|intermediate"),
        ("Class X", r"class\s*x\b|10th|\bssc\b|secondary school|\bicse\b|matriculation"),
    ]
    for name, pat in table:
        if re.search(pat, t):
            return name
    return ""


DEGREE_LEVEL = {
    "Class X": 0, "Class XII": 1, "Diploma": 2, "B.Tech": 3, "B.E.": 3, "BCA": 3, "BBA": 3, "B.Sc": 3,
    "B.A.": 3, "B.Com": 3, "M.Tech": 4, "M.E.": 4, "MCA": 4, "MBA": 4, "M.Sc": 4, "M.A.": 4, "M.Com": 4,
    "M.Phil": 5, "Ph.D": 6,
}
