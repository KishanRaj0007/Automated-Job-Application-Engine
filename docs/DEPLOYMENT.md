# Deploying Venator for free

Venator is one Docker image: web app, background worker, LaTeX and headless Chromium. Pick one of the three setups below. All of them cost nothing. Free-tier terms change, so check the provider's current limits before you start. The limits quoted here were current when this guide was written.

| | A. Oracle Always Free VM | B. Hugging Face Space + Supabase | C. Your own PC |
|---|---|---|---|
| Always on | Yes | Sleeps when idle; a free cron pinger wakes it | Only while the PC is on |
| Auto-apply browser | Yes | Yes | Yes |
| Data | SQLite on the VM's disk | Free Postgres (500 MB) | SQLite on your disk |
| Effort | Medium (one-time server setup) | Low | Lowest |
| Card needed at sign-up | Yes (identity check, not charged) | No | No |

**Recommendation:** A if you can get an Oracle account, otherwise B.

---

## Before any setup: generate a secret key

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put it in `SECRET_KEY`. It encrypts stored passwords and tokens (IMAP app password, Google tokens, AI keys). **Keep it safe and never change it.** Changing it makes those stored secrets unreadable, and you would have to reconnect.

---

## A. Oracle Cloud Always Free VM (recommended)

Oracle's Always Free tier includes Arm (Ampere A1) compute: up to 4 OCPUs and 24 GB RAM in total, plus 200 GB of block storage. One small VM is plenty for Venator.

1. Sign up at <https://www.oracle.com/cloud/free/>. Choose a home region close to you, e.g. Mumbai or Hyderabad.
2. **Compute → Instances → Create instance.**
   - Image: **Ubuntu 22.04/24.04**.
   - Shape: **VM.Standard.A1.Flex**, 2 OCPU and 12 GB RAM (stays inside Always Free).
   - Add your SSH key.
   - If you get "out of capacity", retry later or pick another availability domain.
3. **Open ports 80/443.**
   - In the console: **Networking → your VCN → Security list → Add ingress rules** for TCP 80 and 443 from `0.0.0.0/0`.
   - Oracle's Ubuntu images also have a host firewall, so run these on the VM:
     ```bash
     sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
     ```
     ```bash
     sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
     ```
     ```bash
     sudo netfilter-persistent save
     ```
4. Install Docker on the VM:
   ```bash
   curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER && newgrp docker
   ```
5. **Get a free domain for HTTPS.** Use <https://www.duckdns.org>: sign in, create `yourname.duckdns.org` and point it at the VM's public IP. HTTPS is needed for phone install, push notifications and secure cookies.
6. Deploy:
   ```bash
   git clone <your fork of this repository> venator && cd venator
   ```
   ```bash
   cp .env.example .env && nano .env
   ```
   In `.env` set:
   - `PUBLIC_URL=https://yourname.duckdns.org`
   - `SECRET_KEY=…`
   - `ADMIN_EMAIL=you@gmail.com`
   - `DOMAIN=yourname.duckdns.org`

   Then start everything with HTTPS:
   ```bash
   docker compose --profile https up -d --build
   ```
   The first build takes about 10 minutes (TeX Live and Chromium). Caddy obtains a Let's Encrypt certificate automatically.
7. Open `https://yourname.duckdns.org` and register; you become the super-admin. Invite the others from **Admin → Invites**.

**Updates:**

```bash
git pull && docker compose --profile https up -d --build
```

**Backups:** everything lives in the `venator-data` Docker volume (SQLite DB, uploads, PDFs, `secret.key`).

```bash
docker run --rm -v "$(docker volume ls -q | grep venator-data)":/data -v "$PWD":/backup alpine tar czf /backup/venator-$(date +%F).tgz -C / data
```

**Idle reclaim:** Oracle's policy allows it to reclaim Always Free instances that stay almost completely idle for a week. Daily hunts usually keep the VM busy enough. If you want certainty, upgrading the account to Pay-As-You-Go keeps Always Free resources at zero cost and exempts them from reclaim. Read Oracle's current terms first.

---

## B. Hugging Face Space + Supabase (no server to manage)

A free Docker Space gives the app a CPU machine. Its disk is wiped on restart, so data goes into a free Postgres database. Uploaded files and PDFs are stored in the database too.

### 1. Database (Supabase free tier, 500 MB)
1. Create a project at <https://supabase.com>.
2. Go to **Project Settings → Database → Connection string**.
3. Copy the **Session pooler** URI (IPv4), e.g. `postgresql://postgres.xxxx:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres`.

Neon (<https://neon.tech>) works the same way; use its pooled connection string.

### 2. The Space
1. At <https://huggingface.co/new-space> choose **Docker → Blank** and the free CPU hardware. Make it **public** so your phone and the other users can reach it without a Hugging Face login. The app has its own login, and secrets live in Space settings, not in the code.
2. Push this repository to the Space's git remote. Keep this header at the top of the Space's `README.md`:
   ```yaml
   ---
   title: Venator
   sdk: docker
   app_port: 8000
   ---
   ```
3. In **Settings → Variables and secrets**, add:
   - **Secrets:** `SECRET_KEY`, `DATABASE_URL` (from step 1), `TICK_TOKEN` (any long random string).
   - **Variables:**
     - `PUBLIC_URL=https://<user>-<space>.hf.space`
     - `ADMIN_EMAIL=you@gmail.com`
     - `RUN_WORKER=true`
     - `DB_SIZE_LIMIT_MB=500`

### 3. Keep the schedule running
Free Spaces sleep after a period without visits, and Supabase pauses projects that stay inactive for a week. A free pinger keeps both awake and triggers the hunt schedule:

1. Create a free account at <https://cron-job.org>.
2. Add a job that runs **every 15 minutes** and calls `https://<user>-<space>.hf.space/api/system/tick?token=<TICK_TOKEN>`.

Each tick queues whatever is due: hunts on your schedule, e-mail sync, reminders and auto-apply top-ups. The admin dashboard shows the worker as running when ticks arrive.

---

## C. Your own PC

```bash
cp .env.example .env
```

```bash
docker compose up -d --build
```

Open <http://localhost:8000>. Hunts run while the PC is on, and missed schedules catch up when it starts.

**About the build:**
- The first build takes 10–30 minutes (LaTeX and Chromium are large). Later starts take seconds.
- If you stop it with Ctrl+C, run the same command again: finished steps are reused.
- On Windows, a copy downloaded before December 2026 can fail at the LaTeX step with `set: pipefail` and `invalid option name`. That's Windows line endings in a setup script. Pull the latest code and build again; the image now converts them itself.

**Phone access:**
- **Temporary address:** run a free Cloudflare quick tunnel. It prints a random address that changes each time.
  ```bash
  cloudflared tunnel --url http://localhost:8000
  ```
- **Permanent address:** use a free Cloudflare account and domain.

Either way, set `PUBLIC_URL` to the tunnel address.

---

## After deployment: connect the free services (all optional)

Everything below can be entered in **Admin → Settings** after deployment; nothing needs a redeploy.

### Free AI (better JD analysis, bullet wording, answers to open questions)
| Provider | Get a key | Free allowance (approx.) |
|---|---|---|
| Google AI Studio (Gemini) | <https://aistudio.google.com/apikey> | a few hundred requests/day |
| Groq | <https://console.groq.com/keys> | ~1,000 requests/day |
| OpenRouter (`:free` models) | <https://openrouter.ai/keys> | ~50 requests/day |
| Ollama on your PC | <https://ollama.com> | unlimited, private, needs the PC on |

- **Budgets:** set each provider's daily budget (`*_rpd`) a little below its real limit. Venator spreads work across providers and falls back to rules when budgets run out.
- **Checking usage:** see **Admin → Overview → Free AI budgets**, and use the **Test** buttons on the Settings tab.

### Reading your inbox (application updates and job-alert e-mails)
**Recommended: an IMAP App Password.** It needs no Google Cloud project and doesn't expire.
1. Turn on 2-Step Verification for the Google account.
2. Create an App Password at <https://myaccount.google.com/apppasswords>.
3. In Venator go to **Integrations → E-mail (IMAP)** and enter the address and the 16-character app password.

Other providers (Outlook, Zoho, …) work with their IMAP host.

**Then create job alerts** on LinkedIn, Naukri, Indeed, Internshala, Glassdoor, foundit and Instahyre, sent to the same inbox. Choose the most frequent option ("as they're posted" or "daily"). Venator reads each alert and pulls out the jobs. This is the compliant way to cover sites that forbid scraping.

### Google Calendar (and optionally Gmail through Google sign-in)
1. Create a project at <https://console.cloud.google.com>.
2. Enable the **Google Calendar API**, and the **Gmail API** if you want Gmail through Google rather than IMAP.
3. Configure the **OAuth consent screen**: External, add each user as a test user.
4. **Publish** the app to "In production". Unpublished ("Testing") apps get sign-ins that expire every 7 days. A production app that isn't verified shows a "Google hasn't verified this app" screen; each user clicks *Advanced → Continue* once.
5. Under **Credentials**, create an **OAuth client ID** (type: Web application) with this authorised redirect URI: `<PUBLIC_URL>/api/integrations/google/callback`.
6. Put the client ID and secret in **Admin → Settings**. Each user then clicks **Integrations → Connect Google**.

**No Google project?** Every user also gets a private **ICS calendar feed** (Calendar page). Subscribe to it from Google Calendar, Apple or Outlook. Google refreshes subscribed feeds slowly (several hours), so the direct connection is better for same-day interviews.

### E-mail sending (password resets and notification e-mails)
Use Gmail SMTP with another App Password:
- `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`
- `SMTP_USER` and `SMTP_FROM` set to your address
- `SMTP_PASSWORD` set to the app password

Brevo's free plan (300 e-mails/day) works too.

Without SMTP, the admin can still create password-reset links in **Admin → Users**.

### Phone notifications
Open the site on your phone and install it: Android shows an *Install* prompt; on iPhone use *Share → Add to Home Screen* (iOS 16.4+ for push). Then turn on push in **Settings**. The keys are generated automatically.

### Optional free job APIs
- Adzuna (<https://developer.adzuna.com>): India and 15 more countries.
- Jooble (<https://jooble.org/api/about>).

Add the keys in **Admin → Settings**, then enable the sources in **Admin → Job sources**.

---

## Sizing and limits

The **resource advisor** (Admin → Overview) watches:
- database size against your quota;
- AI budgets;
- worker liveness;
- LaTeX availability.

It recommends changes before anything breaks.

Rough numbers for two users:
- a few thousand job rows a month;
- about 60 KB per resume PDF;
- old jobs and logs are pruned automatically (`job_retention_days`, `log_retention_days`).

That stays well inside 500 MB.

On small machines keep `MAX_BROWSER_CONCURRENCY=1`. Each Chromium instance needs about 300–500 MB of RAM.
