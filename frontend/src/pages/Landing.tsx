import {
  ArrowRight, BellRing, Bot, BrainCircuit, CalendarClock, Check, Clock4, FileCheck2, Fingerprint, Gauge, Lock, MailSearch, Radar, Share, ShieldCheck,
  Smartphone, Sparkles, Target, X, Zap,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Logo";
import { Button, cx } from "../components/ui";
import { useAuth } from "../lib/auth";
import { useInstall } from "../lib/pwa";

const FEATURES: { icon: ReactNode; title: string; text: string }[] = [
  { icon: <Radar />, title: "Fresh-first discovery", text: "Pulls openings straight from company ATS boards (Greenhouse, Lever, Ashby, Workday…), career pages, free job APIs and your job-alert e-mails – newest first, deduplicated across platforms." },
  { icon: <Clock4 />, title: "Honest freshness", text: "Every card shows the original posting date, when Venator first saw it and whether it is a repost – old listings never masquerade as new." },
  { icon: <Target />, title: "Explainable matching", text: "Match %, eligibility, matched / missing skills, relevant projects and the exact reasons – optimistic, but never ignoring experience or graduation-year rules." },
  { icon: <FileCheck2 />, title: "Your template, tailored", text: "Upload your LaTeX (or use Jake's template). For each job it picks your most relevant projects and skills from your career bank – the layout never changes." },
  { icon: <Fingerprint />, title: "Zero fabrication", text: "Everything on a tailored resume comes from your verified career bank. Rewrites that add numbers, skills or claims are rejected automatically." },
  { icon: <Bot />, title: "Auto-apply with guard-rails", text: "Fills supported application forms, attaches the tailored PDF and submits within your daily/weekly limits. CAPTCHAs and OTPs are handed to you – never bypassed." },
  { icon: <MailSearch />, title: "Inbox intelligence", text: "Reads application e-mails (read-only) and moves each application to Assessment, Interview, Offer or Rejected automatically." },
  { icon: <CalendarClock />, title: "Calendar autopilot", text: "Interviews and online assessments land in Google Calendar with prep blocks and reminders 2 days, 1 day and 2 hours ahead." },
  { icon: <Gauge />, title: "Resource-aware", text: "A built-in advisor tunes hunt frequency, AI usage and application limits to the free quotas you actually have." },
];

const STEPS = [
  { n: "01", title: "Load your career bank", text: "Drop in your resume (PDF/DOCX/LaTeX), transcripts and certificates. Everything is extracted and editable." },
  { n: "02", title: "Set the hunt", text: "Job types, domains, experience, locations, pay, companies to chase or avoid – as many profiles as you like." },
  { n: "03", title: "Let it run", text: "On your schedule it hunts, ranks, tailors resumes and applies – then watches your inbox for replies." },
  { n: "04", title: "Show up prepared", text: "Interview invites become calendar events with prep time. You only step in where a human is required." },
];

export default function Landing() {
  const { status } = useAuth();
  const authed = !!status?.authenticated;
  return (
    <div className="relative min-h-screen overflow-x-hidden">
      <div className="pointer-events-none absolute inset-0 grid-bg [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_75%)]" />
      <nav className="relative z-10 mx-auto flex h-20 max-w-7xl items-center justify-between px-5 sm:px-8">
        <Link to="/" className="flex items-center gap-2.5">
          <Logo className="h-9 w-9" />
          <span className="font-display text-xl font-bold tracking-tight text-white">Venator</span>
        </Link>
        <div className="flex items-center gap-2">
          {authed ? (
            <Link to="/app"><Button variant="primary" icon={<ArrowRight className="h-4 w-4" />}>Open dashboard</Button></Link>
          ) : (
            <>
              <Link to="/login"><Button variant="ghost">Sign in</Button></Link>
              <Link to="/register"><Button variant="primary">{status?.needs_setup ? "Set up" : "Get started"}</Button></Link>
            </>
          )}
        </div>
      </nav>

      {/* hero */}
      <section className="relative z-10 mx-auto grid max-w-7xl items-center gap-12 px-5 pb-20 pt-8 sm:px-8 lg:grid-cols-[1.1fr_.9fr] lg:pt-16">
        <div className="animate-fade-up">
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-blood-600/30 bg-blood-600/10 px-3 py-1 text-xs font-medium text-blood-200">
            <Sparkles className="h-3.5 w-3.5" /> Private · free to run · no paid APIs
          </div>
          <h1 className="font-display text-[42px] font-bold leading-[1.02] tracking-tight text-white sm:text-6xl lg:text-7xl">
            Stop hunting.
            <br />
            <span className="text-gradient">Start getting hired.</span>
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-zinc-400">
            Venator finds openings minutes after they go live, tailors your own resume to every one of them, applies within the limits you set and tracks every reply – while you prepare for interviews.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Link to={authed ? "/app" : status?.needs_setup ? "/register" : "/login"}>
              <Button size="lg" variant="primary" icon={<Zap className="h-5 w-5" />}>{authed ? "Go to dashboard" : status?.needs_setup ? "Create the admin account" : "Sign in to start"}</Button>
            </Link>
            <a href="#how"><Button size="lg" variant="ghost">How it works</Button></a>
          </div>
          <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-zinc-500">
            {["Your template, untouched", "CAPTCHA never bypassed", "Data isolated per user"].map((t) => (
              <span key={t} className="inline-flex items-center gap-1.5"><Check className="h-4 w-4 text-blood-500" />{t}</span>
            ))}
          </div>
        </div>
        <HeroRadar />
      </section>

      {/* features */}
      <section className="relative z-10 mx-auto max-w-7xl px-5 py-16 sm:px-8">
        <SectionTitle kicker="What makes it different" title="An entire job-search team, running on free infrastructure" />
        <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f, i) => (
            <div key={f.title} className="card card-hover group relative overflow-hidden p-6" style={{ animationDelay: `${i * 40}ms` }}>
              <div className="pointer-events-none absolute -right-12 -top-12 h-32 w-32 rounded-full bg-blood-600/0 blur-2xl transition duration-500 group-hover:bg-blood-600/20" />
              <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl border border-blood-600/30 bg-blood-600/10 text-blood-400 [&>svg]:h-5 [&>svg]:w-5">{f.icon}</div>
              <h3 className="font-display text-lg font-semibold text-white">{f.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-zinc-400">{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      {/* how */}
      <section id="how" className="relative z-10 mx-auto max-w-7xl px-5 py-16 sm:px-8">
        <SectionTitle kicker="How it works" title="Four steps. Then it runs on its own." />
        <div className="mt-12 grid gap-4 md:grid-cols-4">
          {STEPS.map((s, i) => (
            <div key={s.n} className="relative">
              <div className="card h-full p-6">
                <div className="font-display text-4xl font-bold text-blood-600/80">{s.n}</div>
                <h3 className="mt-3 font-display text-lg font-semibold text-white">{s.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-zinc-400">{s.text}</p>
              </div>
              {i < 3 && <ArrowRight className="absolute -right-3.5 top-1/2 z-10 hidden h-5 w-5 -translate-y-1/2 text-blood-600 md:block" />}
            </div>
          ))}
        </div>
      </section>

      {/* trust */}
      <section className="relative z-10 mx-auto max-w-7xl px-5 py-16 sm:px-8">
        <div className="card relative overflow-hidden p-8 sm:p-12">
          <div className="pointer-events-none absolute -left-20 -top-20 h-72 w-72 rounded-full bg-blood-600/15 blur-3xl" />
          <div className="relative grid gap-10 lg:grid-cols-2">
            <div>
              <div className="text-xs font-semibold uppercase tracking-[0.18em] text-blood-400">Built to be trusted</div>
              <h2 className="mt-3 font-display text-3xl font-bold tracking-tight text-white sm:text-4xl">Aggressive about opportunities. Strict about honesty.</h2>
              <p className="mt-4 leading-relaxed text-zinc-400">
                Venator plays by each site's rules: official ATS APIs and job-alert e-mails instead of scraping logged-in pages, robots.txt respected, and a human hand-over whenever a site asks for a CAPTCHA, OTP or consent.
              </p>
            </div>
            <ul className="space-y-4">
              {[
                [<Lock key="l" />, "Private by design", "Every resume, e-mail and application is scoped to its owner. Secrets are encrypted at rest."],
                [<ShieldCheck key="s" />, "Never fabricates", "Tailoring only selects and rephrases facts already in your bank – new skills or numbers are rejected."],
                [<BrainCircuit key="b" />, "AI optional", "Works fully on rules. Plug in free Gemini/Groq keys for smarter JD analysis – within their free quotas."],
                [<BellRing key="n" />, "Only what matters", "Push and e-mail only for interviews, assessments, offers and things that need you."],
              ].map(([icon, t, d]) => (
                <li key={t as string} className="flex gap-4">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blood-600/15 text-blood-400 [&>svg]:h-5 [&>svg]:w-5">{icon}</div>
                  <div>
                    <div className="font-medium text-white">{t}</div>
                    <div className="mt-0.5 text-sm text-zinc-400">{d}</div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="relative z-10 mx-auto max-w-4xl px-5 pb-24 pt-10 text-center sm:px-8">
        <h2 className="font-display text-4xl font-bold tracking-tight text-white sm:text-5xl">Your next offer is already posted.</h2>
        <p className="mt-4 text-lg text-zinc-400">Let Venator find it first.</p>
        <Link to={authed ? "/app" : "/login"} className="mt-8 inline-block">
          <Button size="lg" variant="primary" icon={<Radar className="h-5 w-5" />}>{authed ? "Open dashboard" : "Start hunting"}</Button>
        </Link>
      </section>
      <footer className="relative z-10 border-t border-white/[0.05] py-8 text-center text-xs text-zinc-600">Venator · private job-hunting engine · self-hosted on free infrastructure</footer>
      <InstallPopup />
    </div>
  );
}

function SectionTitle({ kicker, title }: { kicker: string; title: string }) {
  return (
    <div className="mx-auto max-w-2xl text-center">
      <div className="text-xs font-semibold uppercase tracking-[0.18em] text-blood-400">{kicker}</div>
      <h2 className="mt-3 font-display text-3xl font-bold tracking-tight text-white sm:text-4xl">{title}</h2>
    </div>
  );
}

/** Animated radar with "blips" = jobs being discovered. Pure CSS/SVG, no data. */
function HeroRadar() {
  const blips = [
    { x: 68, y: 30, t: "SDE Intern · Bangalore", s: 91 },
    { x: 26, y: 62, t: "Backend Engineer · Remote", s: 84 },
    { x: 74, y: 72, t: "Java Developer · Pune", s: 78 },
  ];
  return (
    <div className="relative mx-auto aspect-square w-full max-w-[520px] animate-fade-up [animation-delay:120ms]">
      <div className="absolute inset-0 rounded-full border border-blood-600/20 bg-[radial-gradient(circle,rgba(224,18,42,.12),transparent_65%)]" />
      {[0.25, 0.5, 0.75].map((r) => (
        <div key={r} className="absolute rounded-full border border-blood-600/15" style={{ inset: `${r * 50}%` }} />
      ))}
      <div className="absolute inset-0 overflow-hidden rounded-full">
        <div className="absolute left-1/2 top-1/2 h-1/2 w-1/2 origin-top-left animate-[spin_4s_linear_infinite]" style={{ background: "conic-gradient(from 0deg, rgba(248,40,60,.45), transparent 60deg)" }} />
      </div>
      <div className="absolute left-1/2 top-0 h-full w-px bg-blood-600/10" />
      <div className="absolute left-0 top-1/2 h-px w-full bg-blood-600/10" />
      <div className="absolute left-1/2 top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-blood-500 shadow-glow" />
      {blips.map((b, i) => (
        <div key={i} className="absolute" style={{ left: `${b.x}%`, top: `${b.y}%` }}>
          <span className="block h-2.5 w-2.5 animate-pulse-ring rounded-full bg-blood-400" />
          <div className={cx("card absolute top-4 w-max animate-fade-up border-white/10 bg-ink-800/90 px-3 py-2 text-xs shadow-2xl", i === 1 ? "left-0" : "right-0")} style={{ animationDelay: `${400 + i * 300}ms` }}>
            <div className="font-medium text-white">{b.t}</div>
            <div className="mt-0.5 flex items-center gap-1.5 text-zinc-400">
              <span className="inline-block h-1.5 w-1.5 rounded-full bg-emerald-400" />
              {b.s}% match · just posted
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Side pop-up inviting phone users (and desktop Chrome/Edge) to install the PWA. */
function InstallPopup() {
  const install = useInstall();
  const [show, setShow] = useState(false);
  const [howto, setHowto] = useState(false);
  useEffect(() => {
    if (install.installed || localStorage.getItem("venator_install_dismissed")) return;
    const t = setTimeout(() => setShow(true), 2500);
    return () => clearTimeout(t);
  }, [install.installed]);
  if (!show || install.installed) return null;
  const dismiss = () => {
    localStorage.setItem("venator_install_dismissed", String(Date.now()));
    setShow(false);
  };
  return (
    <div className="fixed bottom-4 right-4 z-50 w-[min(92vw,360px)] animate-slide-in">
      <div className="card relative overflow-hidden border-blood-600/30 bg-ink-850/95 p-5 shadow-glow">
        <button onClick={dismiss} className="absolute right-3 top-3 rounded-lg p-1 text-zinc-500 hover:bg-white/5 hover:text-white" aria-label="Dismiss">
          <X className="h-4 w-4" />
        </button>
        <div className="flex gap-4">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl red-gradient text-white"><Smartphone className="h-6 w-6" /></div>
          <div>
            <div className="font-display font-semibold text-white">Install Venator on your phone</div>
            <p className="mt-1 text-sm text-zinc-400">One tap from your home screen, full-screen, with push alerts for interviews and offers.</p>
          </div>
        </div>
        {howto || (install.ios && !install.canPrompt) ? (
          <ol className="mt-4 space-y-2 rounded-xl border border-white/[0.06] bg-ink-900/70 p-3 text-sm text-zinc-300">
            {install.ios ? (
              <>
                <li className="flex items-center gap-2">1. Tap <Share className="h-4 w-4 text-sky-400" /> <b>Share</b> in Safari's toolbar</li>
                <li>2. Choose <b>Add to Home Screen</b></li>
                <li>3. Open Venator from the new icon</li>
              </>
            ) : (
              <>
                <li>1. Open this page in Chrome (Android) or Chrome/Edge (desktop)</li>
                <li>2. Use the browser menu → <b>Install app</b> / <b>Add to Home screen</b></li>
              </>
            )}
          </ol>
        ) : (
          <div className="mt-4 flex gap-2">
            <Button variant="primary" className="flex-1" onClick={async () => (install.canPrompt ? (await install.prompt()) && setShow(false) : setHowto(true))}>
              Install app
            </Button>
            <Button variant="ghost" onClick={dismiss}>Later</Button>
          </div>
        )}
      </div>
    </div>
  );
}
