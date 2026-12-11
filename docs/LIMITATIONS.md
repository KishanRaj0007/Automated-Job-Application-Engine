# Limitations: what can't be fully automated for free, and what Venator does instead

This is the plain list. Nothing here is hidden behind a fake "working" status: the app shows each case for what it is. Assisted jobs are labelled **Assisted** and failures appear in Health.

## 1. Job boards that forbid automation

**What can't be done.** LinkedIn, Naukri, Indeed, Glassdoor, Wellfound, Instahyre, foundit and Internshala's apply flow all require your login. Their terms prohibit bots, and they actively block them with CAPTCHAs, rate limits and account bans. Automating them risks **your account**, and it is not something a free, legal tool should do.

**What Venator does:**
- **Discovery through your own job-alert e-mails.** You create alerts on each site; Venator reads them from your inbox and extracts every job, with link, company, title and location. It enriches the description from the public page where allowed. This works as fast as the site sends alerts.
- **Assisted apply.** For these jobs Venator prepares the tailored PDF and your answers. The Action center shows **Open job**, then **I've applied**, and tracking starts.
- **LinkedIn guest search** is an *opt-in* source, off by default. It uses LinkedIn's public logged-out search with the `f_TPR` freshness window (the "time-URL trick" for very recent postings). LinkedIn's terms and robots.txt disallow it. It is paced and stops at the first block, but turning it on is your decision (Admin → Job sources).

**What this means for volume.** In the Indian fresher market much of the supply sits on Naukri and LinkedIn. Expect fully automatic submissions to be a **minority** of your applications. They go mainly to product companies and startups whose career sites use Greenhouse, Lever, Ashby, Workable, Recruitee or SmartRecruiters (70 such companies are pre-seeded; add more under Companies). The rest are prepared for one-click manual applying. A daily limit of 30–50 is realistic for *prepared* applications; how many of those submit fully automatically depends on where the matching jobs are posted that day.

## 2. Company sites that need an account
Workday, Taleo, iCIMS and SuccessFactors make you create a candidate account per company, often with e-mail verification. These are **assisted**. Workday listings are still *discovered* automatically through the public job-board endpoint.

## 3. CAPTCHAs, OTPs and consent
These are never bypassed or solved by a third-party service. When a form shows one:
- **Live takeover:** the attempt pauses and you get a notification. From the Action center you take over the live browser (click and type on a streamed view) for up to 10 minutes.
- **Consent boxes:** these are ticked only if you enabled **auto-consent** in Automation. Otherwise you confirm each one.
- **Unusual questions:** questions the profile can't answer are asked once and then remembered. With an AI key, a draft answer is proposed from your verified profile. In *review-first* mode you approve every form before it is sent.

## 4. Free AI is optional and rate-limited
- **Daily caps:** free tiers (Gemini, Groq, OpenRouter) have daily request caps that change over time.
- **Fallback:** when no key is set or budgets run out, Venator uses its rule-based engine for everything.
- **Where quality differs:** it's best with AI on (a) reading unusual job descriptions, (b) rewording bullets toward a job, and (c) drafting answers to open-ended questions.
- **Guard on AI rewrites:** every rewrite is checked against the original bullet. One that introduces a number or a skill you don't have, changes the length a lot, or slips into first person is discarded and listed as rejected on the resume page. The check is mechanical, so read AI-polished bullets once.
- **Ollama:** this keeps everything private and unlimited, but needs your PC running.

## 5. Gmail and Google Calendar
- **Inbox reading:** IMAP with an App Password is the recommended free route. It needs 2-Step Verification on the Google account, and the app password stops working if the account password changes.
- **Google sign-in instead of IMAP:** this needs your own (free) Google Cloud project. If the consent screen stays in "Testing", Google expires sign-ins every 7 days. Publishing it unverified avoids that but shows an "unverified app" warning once per user. Google's verification for the Gmail scope involves a paid security assessment, so it is not pursued.
- **ICS feed:** the fallback calendar feed is refreshed by Google on its own schedule, often several hours. Same-day events need the direct connection.
- **Classification errors:** e-mail classification can be wrong on unusual wording. You can change the category, link an e-mail to the right job, or unlink it, and the status follows.

## 6. Free hosting
- **Hugging Face Spaces** sleep when idle and have no persistent disk. Hence the external Postgres and the cron pinger. A sleeping Space wakes in under a minute, and schedules missed while asleep run on the next tick.
- **Supabase** free projects pause after a week of inactivity. The pinger prevents that. The 500 MB quota is watched by the resource advisor, and retention settings prune old jobs and logs.
- **Oracle Always Free** capacity is sometimes unavailable in popular regions. Idle instances can be reclaimed (see DEPLOYMENT.md).
- **One browser at a time** is the safe default on small machines, so auto-applying is sequential: each application takes about 20–60 s.

## 7. Resume templates
- **Fidelity:** a LaTeX resume built from the common macro families (Jake's `\resumeSubheading` / `\resumeItem` style and similar list-based templates) is reproduced exactly, and tailoring changes only which entries and bullets appear and in what order.
- **Unsupported structures:** templates with very custom structures (tables, multi-column layouts built with minipages, `\input`ed files) may not be fully understood. The import screen tells you what was recognised; unrecognised sections stay untouched or you can fall back to Jake's template.
- **Fonts:** templates using fonts outside the installed TeX packages need those packages. `backend/scripts/install_tex_extras.sh` adds the common ones (FontAwesome, Source Sans, Open Sans, …).
- **PDF and Word uploads:** a PDF or Word resume is imported as **data** into your career bank. Its visual layout can't be reproduced as LaTeX, so tailored versions use Jake's template, or your LaTeX template if you upload one.
- **Page length:** tailored resumes are fitted to **one page** by default; a template's target page count can be changed. If even the minimum content can't fit, generation reports it instead of shrinking fonts.

## 8. Job data quality
- **Dates:** some sources don't publish a posting date. Then the *first-seen* date is shown and labelled as such. Freshness ranking never treats an old listing as new: reposts of a closed listing are flagged, and duplicates across boards are merged.
- **Eligibility:** this is read from the posting text. Unusual wording can be missed. The matcher is deliberately optimistic, as you asked: only an explicit restriction (for example "CSE only") or an experience requirement above yours makes a job ineligible. Everything else shows up as a concern, not a rejection.
- **Expired links:** these are detected on the next visit and shown in Health.

## 9. Scale
Venator is built for 2–4 people on one server: an in-process worker, SQLite or a small Postgres, and in-memory rate limits. It is not meant for hundreds of users.
