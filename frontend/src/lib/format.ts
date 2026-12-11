export function parseDate(s?: string | null): Date | null {
  if (!s) return null;
  const d = new Date(s);
  return isNaN(d.getTime()) ? null : d;
}

export function ago(s?: string | null, short = false): string {
  const d = parseDate(s);
  if (!d) return "—";
  const sec = (Date.now() - d.getTime()) / 1000;
  const fut = sec < 0;
  const a = Math.abs(sec);
  let v: string;
  if (a < 60) v = short ? "now" : "just now";
  else if (a < 3600) v = `${Math.floor(a / 60)}${short ? "m" : " min"}`;
  else if (a < 86400) v = `${Math.floor(a / 3600)}${short ? "h" : a < 7200 ? " hour" : " hours"}`;
  else if (a < 86400 * 30) v = `${Math.floor(a / 86400)}${short ? "d" : a < 172800 ? " day" : " days"}`;
  else if (a < 86400 * 365) v = `${Math.floor(a / (86400 * 30))}${short ? "mo" : " mo"}`;
  else v = `${Math.floor(a / (86400 * 365))}y`;
  if (v === "now" || v === "just now") return v;
  return fut ? `in ${v}` : `${v} ago`;
}

export function fmtDate(s?: string | null, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" }): string {
  const d = parseDate(s);
  return d ? d.toLocaleDateString(undefined, opts) : "—";
}

export function fmtDateTime(s?: string | null): string {
  const d = parseDate(s);
  return d ? d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
}

export function fmtTime(s?: string | null): string {
  const d = parseDate(s);
  return d ? d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "—";
}

export function money(min?: number | null, max?: number | null, cur?: string, period?: string, text?: string): string {
  if (min == null && max == null) return text || "";
  const sym = cur === "INR" ? "₹" : cur === "USD" ? "$" : cur === "EUR" ? "€" : cur === "GBP" ? "£" : cur ? cur + " " : "";
  const f = (n: number) => {
    if (cur === "INR") {
      if (n >= 1e5) return `${+(n / 1e5).toFixed(1)}L`;
      if (n >= 1e3) return `${+(n / 1e3).toFixed(0)}k`;
    }
    if (n >= 1e6) return `${+(n / 1e6).toFixed(1)}M`;
    if (n >= 1e3) return `${+(n / 1e3).toFixed(0)}k`;
    return String(Math.round(n));
  };
  const per = period === "year" ? "/yr" : period === "month" ? "/mo" : period === "hour" ? "/hr" : "";
  if (min != null && max != null && min !== max) return `${sym}${f(min)}–${f(max)}${per}`;
  return `${sym}${f((max ?? min) as number)}${per}`;
}

export function titleCase(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const JOB_TYPE_LABEL: Record<string, string> = {
  internship: "Internship",
  full_time: "Full-time",
  part_time: "Part-time",
  contract: "Contract",
  trainee: "Graduate trainee",
  other: "Other",
};

export const STATUS_META: Record<string, { label: string; color: string; dot: string }> = {
  discovered: { label: "Discovered", color: "text-zinc-300", dot: "bg-zinc-400" },
  shortlisted: { label: "Shortlisted", color: "text-sky-300", dot: "bg-sky-400" },
  ready: { label: "Ready to apply", color: "text-violet-300", dot: "bg-violet-400" },
  applied: { label: "Applied", color: "text-blood-300", dot: "bg-blood-500" },
  awaiting: { label: "Awaiting response", color: "text-amber-300", dot: "bg-amber-400" },
  assessment: { label: "Assessment", color: "text-orange-300", dot: "bg-orange-400" },
  interview: { label: "Interview", color: "text-emerald-300", dot: "bg-emerald-400" },
  offered: { label: "Offered", color: "text-lime-300", dot: "bg-lime-400" },
  rejected: { label: "Rejected", color: "text-zinc-500", dot: "bg-zinc-600" },
  archived: { label: "Archived", color: "text-zinc-500", dot: "bg-zinc-700" },
};

export const EMAIL_CAT: Record<string, { label: string; tone: Tone }> = {
  confirmation: { label: "Confirmation", tone: "blue" },
  assessment: { label: "Assessment", tone: "orange" },
  interview: { label: "Interview", tone: "green" },
  rejection: { label: "Rejection", tone: "zinc" },
  offer: { label: "Offer", tone: "lime" },
  doc_request: { label: "Documents request", tone: "violet" },
  update: { label: "Update", tone: "amber" },
  job_alert: { label: "Job alert", tone: "red" },
  other: { label: "Other", tone: "zinc" },
};

export type Tone = "red" | "green" | "amber" | "blue" | "zinc" | "violet" | "orange" | "lime";

export function scoreTone(score: number): Tone {
  if (score >= 75) return "green";
  if (score >= 60) return "lime";
  if (score >= 45) return "amber";
  return "zinc";
}
