export interface User {
  id: number;
  email: string;
  name: string;
  is_admin: boolean;
  timezone: string;
  onboarding: Record<string, unknown>;
  created_at: string;
}

export interface Job {
  id: number;
  title: string;
  company: string;
  company_id: number | null;
  location: string;
  country: string;
  workplace: string;
  job_type: string;
  experience_min: number | null;
  experience_max: number | null;
  salary_text: string;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string;
  salary_period: string;
  apply_url: string;
  ats: string;
  posted_at: string | null;
  first_seen_at: string | null;
  last_seen_at: string | null;
  updated_at: string | null;
  deadline: string | null;
  is_active: boolean;
  closed_at: string | null;
  link_status: string;
  age_hours: number | null;
  is_repost: boolean;
  posted_date_known: boolean;
  description?: string;
  requirements?: Record<string, any>;
  analysis_method?: string;
}

export interface Match {
  matched_skills?: string[];
  missing_skills?: string[];
  partial_skills?: [string, string][];
  strengths?: string[];
  concerns?: string[];
  rejection_reasons?: string[];
  preference_issues?: string[];
  relevant_items?: { id: number; kind: string; title: string; organization: string; skills: string[] }[];
  breakdown?: Record<string, number | string>;
  score?: number;
}

export interface UserJob {
  id: number;
  job: Job;
  score: number;
  rank: number;
  eligibility: "eligible" | "likely" | "ineligible" | "unknown";
  recommendation: "apply" | "consider" | "skip" | "";
  status: string;
  starred: boolean;
  hidden: boolean;
  seen: boolean;
  applied_at: string | null;
  applied_via: string;
  resume_version_id: number | null;
  queued_for_apply: boolean;
  job_profile_id: number | null;
  freshness: "new" | "recent" | "older" | "reposted" | "unknown";
  matched_at: string | null;
  updated_at: string | null;
  days_since_applied: number | null;
  last_email_at: string | null;
  match: Match;
  sources?: string[] | { source: string; url: string; first_seen_at: string; last_seen_at: string }[];
  resume?: { id: number; label: string; created_at?: string } | null;
  notes?: string;
  emails?: number | Email[];
}

export interface Limits {
  daily_limit: number;
  weekly_limit: number;
  today: number;
  week: number;
  global_cap: number;
  global_today: number;
  in_flight: number;
  remaining_today: number;
  remaining_week: number;
  queued?: number;
  apply_enabled?: boolean;
  mode?: string;
}

export interface Attempt {
  id: number;
  user_job_id: number;
  mode: string;
  adapter: string;
  status: string;
  needs: {
    type?: "questions" | "consent" | "review" | "live" | "assisted";
    questions?: { id: string; label: string; kind: string; options?: string[] | null }[];
    url?: string;
    reason?: string;
    note?: string;
    message?: string;
    live_file_id?: number;
    updated?: string;
  };
  answers: { label: string; value: string; source: string }[];
  log: { t: string; msg: string }[];
  error: string;
  confirmation_text: string;
  screenshot: boolean;
  resume_version_id: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  job: Job | null;
}

export interface Resume {
  id: number;
  label: string;
  kind: string;
  job_id: number | null;
  user_job_id: number | null;
  template_id: number | null;
  parent_id: number | null;
  pages: number;
  method: string;
  status: string;
  error: string;
  created_at: string;
  has_pdf: boolean;
  keywords: string[];
  rewrites_count: number;
  job?: { title: string; company: string; status: string } | null;
  used_for_application?: boolean;
  tex_source?: string;
  selection?: any;
  rewrites?: { before: string; after: string; item?: string }[];
  history?: Resume[];
  versions?: Resume[];
}

export interface Email {
  id: number;
  sender: string;
  subject: string;
  snippet: string;
  received_at: string;
  category: string;
  confidence: number;
  user_job_id: number | null;
  extracted: Record<string, any>;
  method: string;
  body?: string;
  job?: { title: string; company: string; status: string } | null;
}

export interface CalEvent {
  id: number;
  kind: string;
  title: string;
  description: string;
  location: string;
  start_at: string;
  end_at: string | null;
  all_day: boolean;
  user_job_id: number | null;
  email_id: number | null;
  google_link: string;
  sync_status: string;
  sync_error: string;
  job?: { title: string; company: string } | null;
}

export interface ProfileItem {
  id: number;
  kind: string;
  title: string;
  organization: string;
  location: string;
  start_date: string;
  end_date: string;
  dates_text: string;
  url: string;
  tech: string[];
  details: Record<string, any>;
  bullets: { id: string; text: string; hidden: boolean; from_template?: boolean }[];
  include: string;
  section: string;
  verified: boolean;
  sort_order: number;
  source_doc_id: number | null;
  from_template: boolean;
  updated_at: string | null;
}

export interface Skill {
  id: number;
  name: string;
  canonical: string;
  category: string;
  group: string;
  proficiency: string;
  include: string;
  source: string;
  sort_order: number;
}

export interface Doc {
  id: number;
  kind: string;
  title: string;
  filename: string;
  mime: string;
  size: number;
  parse_status: string;
  parse_result: Record<string, any>;
  parse_error: string;
  created_at: string;
  has_file: boolean;
}

export interface Notif {
  id: number;
  type: string;
  title: string;
  body: string;
  link: string;
  severity: string;
  read: boolean;
  created_at: string;
}

export interface Activity {
  id: number;
  category: string;
  action: string;
  message: string;
  level: string;
  at: string;
  data?: any;
  user?: string;
}

export interface JobProfile {
  id: number;
  name: string;
  active: boolean;
  config: JobProfileConfig;
  updated_at: string | null;
  queries?: string[];
}

export interface JobProfileConfig {
  job_types: string[];
  experience: { preset: string; min: number | null; max: number | null };
  compensation: { mode: string; min_amount: number; period: string; currency: string };
  workplace: string[];
  international: boolean;
  cities: string[];
  countries: string[];
  domains: string[];
  custom_domains: string[];
  keywords: string[];
  exclude_keywords: string[];
  required_skills: string[];
  preferred_skills: string[];
  titles: string[];
  companies_preferred: string[];
  companies_excluded: string[];
  company_types: string[];
  visa_sponsorship: boolean;
  education: { grad_year: number | null; degree: string; branch: string; cgpa: number | null; backlogs: number | null };
  deadline_within_days: number | null;
  freshness_days: number;
  min_score: number;
  search_queries?: string[];
  [k: string]: unknown;
}

export interface Company {
  id: number;
  name: string;
  website: string;
  careers_url: string;
  ats: string;
  ats_token: string;
  company_type: string;
  monitored: boolean;
  seeded: boolean;
  last_checked_at: string | null;
  last_ok_at: string | null;
  last_error: string;
  consecutive_failures: number;
  jobs_last_seen: number;
  list_type: "whitelist" | "blacklist" | "neutral";
  watch: boolean;
  notes: string;
  open_jobs: number;
}

export interface Automation {
  discovery_enabled: boolean;
  resume_enabled: boolean;
  apply_enabled: boolean;
  email_enabled: boolean;
  calendar_enabled: boolean;
  schedule: { mode: string; weekdays: number[]; times: string[]; interval_hours: number; every_n_days: number; anchor: string };
  apply_rules: {
    min_score: number;
    eligibility: string[];
    job_types: string[];
    only_whitelist: boolean;
    allow_generic: boolean;
    ai_answers: boolean;
    auto_consent: boolean;
    max_age_days: number;
  };
  daily_limit: number;
  weekly_limit: number;
  apply_mode: "auto" | "review" | "dry_run";
  notify: Record<string, { push?: boolean; email?: boolean }>;
  notify_effective: Record<string, { push: boolean; email: boolean }>;
  notify_types: string[];
  last_hunt_at: string | null;
  last_email_sync_at: string | null;
  next_hunt_at: string | null;
  admin_overrides: { max_daily?: number; max_weekly?: number };
}
