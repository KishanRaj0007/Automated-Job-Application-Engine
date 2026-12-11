"""Classify application-related e-mails and pull out the useful details
(company, role, dates, meeting / assessment links). Rules first; an optional
free LLM pass only for e-mails that look job-related but are ambiguous."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.utils import parseaddr
from zoneinfo import ZoneInfo

CATEGORIES = ["confirmation", "assessment", "interview", "rejection", "offer", "doc_request", "job_alert", "update", "other"]

ALERT_SENDERS = re.compile(r"jobalerts-noreply@linkedin\.com|jobs-noreply@linkedin\.com|naukri\.com|indeed\.com|internshala\.com|glassdoor\.com|foundit\.in|instahyre\.com|wellfound\.com|cutshort\.io|hirist", re.I)
ATS_SENDERS = re.compile(r"greenhouse(-mail)?\.io|lever\.co|ashbyhq\.com|workablemail\.com|workable\.com|smartrecruiters\.com|myworkday|workday\.com|icims\.com|taleo|successfactors|recruitee\.com|bamboohr|jobvite|hire\.lever|freshteam|zohorecruit|keka|darwinbox|superset|hackerrank|hackerearth|codility|mettl|codesignal|imocha|testgorilla|amcat|shl\.com|hirevue|talview", re.I)

R = lambda p: re.compile(p, re.I | re.S)  # noqa: E731
RULES: list[tuple[str, re.Pattern, float]] = [
    ("offer", R(r"\b(offer letter|pleased to (extend|offer)|we.re (delighted|excited|happy) to offer|job offer|offer of employment|congratulations[^.]{0,80}(offer|selected for the (role|position))|letter of intent)\b"), 0.9),
    ("rejection", R(r"\b(unfortunately|regret to inform|not (be )?(moving|proceeding) forward|decided (to|not to) (move|proceed|pursue)[^.]{0,60}(other|another|not)|will not be (moving|proceeding)|not been selected|position has been filled|other candidates (whose|who)|we (have|ve) decided to pursue|keep your (resume|profile|details) on file|not a (match|fit) at this time|unable to offer you)\b"), 0.85),
    ("assessment", R(r"\b(online assessment|coding (test|challenge|assessment|round)|technical (assessment|test)|hackerrank|hackerearth|codility|mettl|codesignal|imocha|testgorilla|amcat|aptitude test|take[- ]home (assignment|task|test)|assessment (link|invitation|invite)|complete (the|this|your) (assessment|test|challenge)|online test|\bOA\b)\b"), 0.8),
    ("interview", R(r"\b(interview (invitation|invite|schedule|scheduled|confirmation|slot|round)|schedule (an|your|a) (interview|call|chat)|invite you (to|for) (an?|the) (interview|call|conversation)|(phone|video|technical|hr|onsite|virtual|final) (interview|screen(ing)?)|meet with (our|the) (team|hiring)|calendly\.com|goodtime\.io|availability for (an?|the) (interview|call)|book a (time|slot)|interview with)\b"), 0.8),
    ("doc_request", R(r"\b(please (share|send|submit|upload|provide)[^.]{0,60}(documents?|transcripts?|marksheets?|certificates?|id proof|pan|aadhaar|references?|portfolio|work samples?)|(additional|following) (documents|information) (is |are )?(required|needed)|background (check|verification)|document (verification|submission))\b"), 0.75),
    ("confirmation", R(r"\b(thank(s| you) for (applying|your application|your interest|submitting)|application (has been |was )?(received|submitted)|we('ve| have) received your application|successfully (applied|submitted)|your application (to|for) .{0,80} (has been|was) (received|submitted)|application confirmation|we received your application)\b"), 0.8),
    ("update", R(r"\b(application (status|update)|your candidacy|status of your application|next steps?|moved (forward|to the next)|shortlisted)\b"), 0.55),
]

MEETING_RX = re.compile(r"https?://[^\s\"'<>]*(?:zoom\.us/j|meet\.google\.com|teams\.microsoft\.com|teams\.live\.com|webex\.com|whereby\.com|chime\.aws|bluejeans\.com|hirevue\.com|talview\.com)[^\s\"'<>]*", re.I)
ASSESS_RX = re.compile(r"https?://[^\s\"'<>]*(?:hackerrank\.com|hackerearth\.com|codility\.com|mettl\.com|codesignal\.com|imocha\.io|testgorilla\.com|myamcat\.com|shl\.com|coderbyte\.com|karat\.(?:io|com)|interviewbit|mercer)[^\s\"'<>]*", re.I)
SCHED_RX = re.compile(r"https?://[^\s\"'<>]*(?:calendly\.com|goodtime\.io|cal\.com|greenhouse\.io/[^\s]*schedul|youcanbook\.me|ashbyhq\.com/[^\s]*(?:interview|schedul))[^\s\"'<>]*", re.I)

COMPANY_SUBJECT_RX = [
    re.compile(r"(?:thank you for (?:applying|your application|your interest) (?:to|at|in|with))\s+(?P<c>[A-Z][\w&.,'’\- ]{1,60}?)(?:[!.,:|\-–]|\s+for\b|$)", re.I),
    re.compile(r"(?:your application (?:to|at|with|for .{1,80}? at))\s+(?P<c>[A-Z][\w&.,'’\- ]{1,60}?)(?:[!.,:|\-–]|$)", re.I),
    re.compile(r"(?:interview (?:with|at)|invitation from|offer from|update from|message from|assessment from|next steps (?:with|at))\s+(?P<c>[A-Z][\w&.,'’\- ]{1,60}?)(?:[!.,:|\-–]|$)", re.I),
    re.compile(r"^(?P<c>[A-Z][\w&.'’\- ]{1,40}?)\s*[|:\-–]\s*(?:application|interview|assessment|your application|thank you)", re.I),
]
ROLE_RX = [
    re.compile(r"(?:for|the)\s+(?:the\s+)?(?:role|position|opening)\s+(?:of\s+)?[\"“']?(?P<r>[A-Z][\w/&+#.,()'\- ]{2,80}?)[\"”']?(?:\s+(?:at|with|position|role)\b|[.,!]|$)", re.I),
    re.compile(r"(?:applying|application) (?:for|to) (?:the\s+)?[\"“']?(?P<r>[A-Z][\w/&+#.,()'\- ]{2,80}?)[\"”']?\s+(?:role|position|opening|at|with)\b", re.I),
]

FREE_MAIL = {"gmail", "yahoo", "outlook", "hotmail", "icloud", "proton", "protonmail", "zoho", "rediffmail", "live", "aol"}
GENERIC_LOCAL = re.compile(r"no-?reply|do-?not-?reply|notifications?|careers?|jobs?|talent|recruit(ing|ment|er)?|hiring|hr|people|team|mail|info|apply|applications?", re.I)
ATS_DOMAINS = re.compile(r"greenhouse|lever|ashby|workable|smartrecruiters|myworkday|workday|icims|taleo|successfactors|recruitee|bamboohr|jobvite|freshteam|zohorecruit|keka|darwinbox|hackerrank|hackerearth|codility|mettl|codesignal|imocha|testgorilla|linkedin|naukri|indeed|internshala|google|calendly|goodtime", re.I)


@dataclass
class Classified:
    category: str = "other"
    confidence: float = 0.0
    company: str = ""
    role: str = ""
    sender_domain: str = ""
    sender_name: str = ""
    meeting_links: list[str] = field(default_factory=list)
    assessment_links: list[str] = field(default_factory=list)
    scheduling_links: list[str] = field(default_factory=list)
    when: datetime | None = None  # naive UTC
    deadline: datetime | None = None
    method: str = "rules"

    def as_dict(self) -> dict:
        return {
            "company": self.company, "role": self.role, "sender_domain": self.sender_domain, "sender_name": self.sender_name,
            "meeting_links": self.meeting_links[:3], "assessment_links": self.assessment_links[:3], "scheduling_links": self.scheduling_links[:3],
            "when": self.when.isoformat() if self.when else None, "deadline": self.deadline.isoformat() if self.deadline else None,
        }


def sender_parts(sender: str) -> tuple[str, str, str]:
    name, addr = parseaddr(sender or "")
    local, _, domain = addr.lower().partition("@")
    return name.strip().strip('"'), local, domain


def company_from_sender(sender: str) -> str:
    name, local, domain = sender_parts(sender)
    # "Acme Hiring Team" / "Acme Recruiting" / "Acme via Greenhouse"
    n = re.sub(r"\s+(via|@)\s+.*$", "", name, flags=re.I)
    n = re.sub(r"\b(hiring team|recruiting( team)?|recruitment|recruiter|talent( acquisition)?( team)?|careers?|jobs|hr( team)?|human resources|people( ops| operations| team)?|ops|operations|team|no-?reply|notifications?)\b", "", n, flags=re.I).strip(" -|,:&")
    if n and len(n) > 1 and not re.search(r"@|^(the|a)$", n, re.I):
        return n
    base = domain.split(".")
    core = base[-2] if len(base) >= 2 else (base[0] if base else "")
    if core in FREE_MAIL or ATS_DOMAINS.search(domain or ""):
        return ""
    return core.capitalize() if core else ""


DATE_HINT = re.compile(
    r"((?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+)?((?:\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*(?:\d{4})?)|(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s*(?:\d{4})?)|(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4})|(?:\d{4}-\d{2}-\d{2}))"
    r"(?:[,\s]+(?:at|@|from)?\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?(?:\s*(?:ist|utc|gmt|pst|pdt|est|edt|cet|bst|sgt))?))?",
    re.I,
)
TZ_MAP = {"ist": "Asia/Kolkata", "utc": "UTC", "gmt": "UTC", "pst": "America/Los_Angeles", "pdt": "America/Los_Angeles", "est": "America/New_York",
          "edt": "America/New_York", "cet": "Europe/Berlin", "bst": "Europe/London", "sgt": "Asia/Singapore"}


def find_datetime(text: str, received: datetime, user_tz: str = "Asia/Kolkata") -> tuple[datetime | None, datetime | None]:
    """Return (event_time, deadline) as naive UTC. Deadline = 'complete by / before / within N days'."""
    import dateparser

    when = deadline = None
    tzname = user_tz
    for m in DATE_HINT.finditer(text[:6000]):
        chunk = m.group(0)
        ctx = text[max(0, m.start() - 80):m.start()].lower()
        tzm = re.search(r"\b(ist|utc|gmt|pst|pdt|est|edt|cet|bst|sgt)\b", chunk.lower())
        tz = TZ_MAP.get(tzm.group(1)) if tzm else tzname
        dt = dateparser.parse(re.sub(r"\b(ist|utc|gmt|pst|pdt|est|edt|cet|bst|sgt)\b", "", chunk, flags=re.I).strip(),
                              settings={"PREFER_DATES_FROM": "future", "RELATIVE_BASE": received, "DATE_ORDER": "DMY", "RETURN_AS_TIMEZONE_AWARE": False})
        if not dt:
            continue
        if not m.group(3):
            dt = dt.replace(hour=10, minute=0) if dt.hour == 0 and dt.minute == 0 else dt
        aware = dt.replace(tzinfo=ZoneInfo(tz))
        utc = aware.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        if utc < received - timedelta(days=1) or utc > received + timedelta(days=120):
            continue
        if re.search(r"(complete|submit|finish|deadline|due|by|before|expires?|valid (till|until))\W*$", ctx.strip()[-40:]) or re.search(r"deadline|due date|expire", ctx):
            deadline = deadline or utc
        else:
            when = when or utc
    if deadline is None:
        dm = re.search(r"within\s+(\d{1,2}|two|three|five|seven)\s+(days|hours)", text[:6000], re.I)
        if dm:
            n = {"two": 2, "three": 3, "five": 5, "seven": 7}.get(dm.group(1).lower(), None) or int(dm.group(1))
            deadline = received + (timedelta(days=n) if dm.group(2).lower() == "days" else timedelta(hours=n))
    return when, deadline


def classify(subject: str, body: str, sender: str, received: datetime, user_tz: str = "Asia/Kolkata") -> Classified:
    c = Classified()
    name, local, domain = sender_parts(sender)
    c.sender_name, c.sender_domain = name, domain
    text = f"{subject}\n{body}"
    if ALERT_SENDERS.search(sender or "") and re.search(r"job alert|jobs? (for you|matching|recommended)|new jobs?|recommended jobs|internships? for you|jobs you may|apply now|is hiring|matching your", text[:3000], re.I) \
            and not re.search(r"your application|application (was|has been) (sent|viewed|submitted)", text[:2000], re.I):
        c.category, c.confidence = "job_alert", 0.9
        return c
    scores: dict[str, float] = {}
    subj_l = subject.lower()
    for cat, rx, w in RULES:
        s_hit = rx.search(subject or "")
        b_hit = rx.search(body[:8000] or "")
        if s_hit or b_hit:
            scores[cat] = max(scores.get(cat, 0), w + (0.1 if s_hit else 0))
    # disambiguation: rejection mails often thank you for applying; offers mention "congratulations"
    if "rejection" in scores and "confirmation" in scores:
        scores.pop("confirmation")
    if "rejection" in scores and ("interview" in scores or "assessment" in scores) and re.search(r"unfortunately|regret|not (be )?(moving|proceeding)", text, re.I):
        scores.pop("interview", None)
        scores.pop("assessment", None)
    if "offer" in scores and re.search(r"offer(ing)? (you )?(an? )?(interview|assessment|opportunity to interview)", text, re.I):
        scores.pop("offer")
    if "interview" in scores and "confirmation" in scores:
        scores.pop("confirmation")
    if "assessment" in scores and "confirmation" in scores and not re.search(r"thank you for applying", subj_l):
        scores.pop("confirmation")
    job_related = bool(ATS_SENDERS.search(sender or "")) or bool(re.search(r"recruit|talent|hiring|careers?|\bhr\b|people", f"{name} {local}", re.I)) or bool(re.search(r"\b(application|applied|candidate|candidacy|position|role|recruit|hiring|interview|resume|job)\b", text[:4000], re.I))
    if scores and job_related:
        best = max(scores, key=lambda k: scores[k])
        c.category, c.confidence = best, min(0.99, scores[best])
    elif scores:
        best = max(scores, key=lambda k: scores[k])
        c.category, c.confidence = best, scores[best] * 0.6
    c.meeting_links = list(dict.fromkeys(MEETING_RX.findall(body)))
    c.assessment_links = list(dict.fromkeys(ASSESS_RX.findall(body)))
    c.scheduling_links = list(dict.fromkeys(SCHED_RX.findall(body)))
    if c.category in ("other", "update") and (c.assessment_links and job_related):
        c.category, c.confidence = "assessment", 0.7
    if c.category in ("other", "update") and (c.meeting_links and job_related and re.search(r"interview|discussion|conversation|call", text, re.I)):
        c.category, c.confidence = "interview", 0.7
    # company / role
    bad_company = re.compile(r"\b(position|role|opening|job|application|candidate|internship)\b|^(the|a|an|our|your)\b", re.I)
    for rx in COMPANY_SUBJECT_RX:
        m = rx.search(subject or "")
        if m and not bad_company.search(m.group("c")):
            c.company = m.group("c").strip(" .,-|")
            break
    if not c.company:
        m = re.search(r"[-–|:]\s*(?P<r>[A-Z][\w/&+#.()' -]{2,60}?)\s+(?:at|@)\s+(?P<c>[A-Z][\w&.' -]{1,40})\s*$", subject or "")
        if m:
            c.company, c.role = m.group("c").strip(), m.group("r").strip()
    if not c.company:
        c.company = company_from_sender(sender)
    if not c.company:
        for rx in COMPANY_SUBJECT_RX[:3]:
            m = rx.search(body[:2000] or "")
            if m and not bad_company.search(m.group("c")):
                c.company = m.group("c").strip(" .,-|")
                break
    for rx in ROLE_RX:
        if c.role:
            break
        m = rx.search(text[:4000])
        if m:
            c.role = m.group("r").strip(" .,-|")
    if c.category in ("interview", "assessment"):
        c.when, c.deadline = find_datetime(f"{subject}\n{body}", received, user_tz)
    return c


AI_PROMPT = """Classify this e-mail about a job application. Categories: confirmation, assessment, interview, rejection, offer,
doc_request, job_alert, update, other. Return JSON {"category":"...","company":"...","role":"...","event_time_iso":null or "YYYY-MM-DDTHH:MM" (local time as written),
"deadline_iso":null or "YYYY-MM-DD"}. Use only information present in the e-mail."""


def ai_classify(subject: str, body: str, sender: str) -> dict | None:
    from ..llm.client import LLMUnavailable, chat_json, is_available

    if not is_available():
        return None
    try:
        data = chat_json([{"role": "system", "content": AI_PROMPT}, {"role": "user", "content": f"From: {sender}\nSubject: {subject}\n\n{body[:5000]}"}],
                         purpose="email_classify", max_tokens=300, temperature=0)
    except (LLMUnavailable, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("category") in CATEGORIES else None
