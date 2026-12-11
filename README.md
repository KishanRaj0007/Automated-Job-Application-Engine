# Venator: a private, automated job and internship hunter

Venator is a self-hosted web app for 2–4 people. It finds new openings that fit each person, checks eligibility honestly, tailors a one-page resume in that person's own LaTeX template, applies automatically where a site allows it, and keeps the tracker up to date from their inbox.

It runs entirely on free services. AI is optional: with no AI key at all, every feature still works on rules. A free Gemini, Groq or OpenRouter key, or a local Ollama, improves job-description analysis, bullet wording and answers to open questions.

> **Honest scope.** LinkedIn, Naukri, Indeed, Internshala, Wellfound and similar sites forbid automated access and need your login. Venator never scrapes them by default and never auto-submits there. Their openings reach Venator through **your own job-alert e-mails**. For those jobs it prepares everything (tailored resume and answers), and you click Apply. Full auto-apply covers company career sites on Greenhouse, Lever, Ashby, Workable, Recruitee and SmartRecruiters, plus simple custom forms. See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## What it does

### Career profile
- Upload your resume (PDF/DOCX/**LaTeX**), transcripts, certificates and project write-ups.
- Education, CGPA, skills, projects, internships, achievements and certifications are extracted into a **career bank** you can edit.
- Nothing is ever invented.

### Your template, kept exactly
- Upload your `.tex` resume and Venator learns its macros.
- An untailored render is **byte-for-byte identical** to your file (this is tested).
- Tailoring only **picks, orders and trims** your verified items to fit one page. Jake's Resume template is the default.

### Job profiles
- Run several hunts at once, e.g. "Java backend – full-time" and "HR internships".
- Each has its own roles and domains, job types, experience, locations, pay, education, skills, preferred/blocked companies, company types, freshness and deadline priority.

### Discovery
Sources:
- official ATS APIs for 70 seeded companies plus any company you add (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee, Workday read-only);
- career pages that publish JSON-LD;
- free feeds (Remotive, Jobicy, Himalayas, RemoteOK, Arbeitnow, Hacker News "Who is hiring", Internshala listings, optional Adzuna/Jooble keys);
- **job-alert e-mails** from LinkedIn, Naukri, Indeed, Internshala, Glassdoor, foundit and Instahyre.

How listings are handled:
- **Duplicates:** listings are merged across platforms.
- **Freshness:** each job shows its *posted* and *first seen* dates. Reposts are flagged, and old listings are never shown as new.

### Matching
- Each job gets a match score with the reasons behind it: matched and missing skills, relevant projects, strengths, concerns, and rejection reasons.
- **Experience requirements are hard rules.**
- **Branch rules are liberal.** All B.Tech branches count unless a posting *explicitly* restricts to CSE/IT; "related branches" means everyone.
- Missing skills never make a job ineligible.

### Auto-apply
- Fills forms from your profile and answer bank and attaches the tailored PDF.
- Rules you control: minimum score, eligibility, job types, whitelist only, posting age, auto-consent.
- Three modes: **automatic**, **review first** or **dry run**.
- **Daily and weekly limits** are always visible. Duplicate applications are blocked.

### You stay in control
- CAPTCHAs, OTPs, consent boxes and unusual questions go to the **Action center**.
- From there you answer once (answers are remembered) or take over the live browser.
- Security checks are never bypassed.

### Tracker and inbox
- **Inbox reading:** Gmail (IMAP App Password or Google sign-in) or any IMAP mailbox is read.
- **Classification:** messages are sorted into confirmation, assessment, interview, rejection, offer or document request, and linked to the right application.
- **Stage updates:** applications move between stages automatically.
- **Board:** a Kanban board covering Shortlisted through Archived.
- **History:** full history with the **exact resume sent to each company**.

### Calendar
- Interviews and online assessments become events, with reminders a day before and an hour before.
- Events sync to **Google Calendar** (or a private ICS feed), and you get a notification when an event is created.

### Insights
- Analytics: daily and monthly volume, funnel, response rate by match score, sources, company table.
- **Skill-gap analysis** with "learn next" suggestions ranked by impact.
- Activity log.

### Notifications
- Push to your phone (installable PWA) and/or e-mail, for important events only.

### Super-admin
- Users and caps, invites, server settings and free-AI budgets.
- Job sources, monitored company boards, background tasks, logs.
- Health monitor and a **resource advisor** that tunes limits to your free quotas.

## Quick start (your own computer)

```bash
cp .env.example .env
docker compose up -d --build
```

Open http://localhost:8000. The first account you register becomes the super-admin. Invite the others from **Admin → Invites**.

Without Docker you need Python 3.12+, Node 20+ and TeX Live (`texlive-latex-extra`, `texlive-fonts-recommended`):

```bash
cd frontend && npm ci && npm run build
```

```bash
cd backend && pip install -r requirements.txt && python -m playwright install chromium
```

```bash
cd backend && uvicorn app.main:app --port 8000
```

## Deploying for free

See **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** for three options:

1. **Oracle Cloud Always Free VM** (recommended): everything on one always-on machine with Docker.
2. **Hugging Face Spaces + free Postgres (Supabase/Neon) + a free cron pinger**: no server to manage.
3. **Your own PC**, with a free Cloudflare Tunnel for phone access.

## Tests

```bash
cd backend && python -m pytest
```

There are 49 tests. They cover:
- accounts and CSRF;
- **data isolation between users** on every route;
- the matching rules above;
- cross-platform de-duplication;
- e-mail classification;
- byte-exact template preservation and "no invented facts" in tailored resumes;
- the auto-apply engine end to end against a **local** HTML form (it never touches a real site).

## Project layout

```
backend/   FastAPI app, SQLAlchemy models, worker, discovery/matching/resume/apply/email services, tests
frontend/  React + TypeScript + Tailwind single-page app (built into backend/app/static)
docs/      DEPLOYMENT.md, LIMITATIONS.md, USER_GUIDE.md
Dockerfile, docker-compose.yml, .env.example
```

How it fits together:
- **Web and API:** one Python process serves both.
- **Background work:** a built-in worker runs hunts, e-mail sync, resume preparation and applications from a database-backed queue.
- **Free hosts that sleep:** a free cron service can call `/api/system/tick` to keep the schedule.
