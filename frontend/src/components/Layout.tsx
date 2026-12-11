import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity, BarChart3, Bell, Bot, Building2, CalendarDays, ChevronRight, Crosshair, Download, FileText, Gauge, KanbanSquare, LogOut, Mail, Menu, Plug,
  Radar, Search, Settings, Shield, SlidersHorizontal, Target, UserRound, X, Zap,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, appLink } from "../lib/api";
import { useAuth, useLogout } from "../lib/auth";
import { ago } from "../lib/format";
import { useInstall } from "../lib/pwa";
import type { Limits, Notif } from "../lib/types";
import { Button, cx, useToast } from "./ui";
import { Logo } from "./Logo";

type NavItem = { to: string; label: string; icon: ReactNode; badge?: number; end?: boolean };

function useCounts() {
  const n = useQuery({ queryKey: ["notif-count"], queryFn: () => api.get<{ items: Notif[]; unread: number }>("/api/notifications?limit=12"), refetchInterval: 60_000 });
  const a = useQuery({ queryKey: ["actions"], queryFn: () => api.get<any[]>("/api/actions"), refetchInterval: 45_000 });
  return { notifs: n.data, actions: a.data?.length ?? 0 };
}

export function Layout() {
  const { user } = useAuth();
  const { notifs, actions } = useCounts();
  const [drawer, setDrawer] = useState(false);
  const loc = useLocation();
  useEffect(() => setDrawer(false), [loc.pathname]);
  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [loc.pathname]);

  const groups: { title: string; items: NavItem[] }[] = [
    {
      title: "Hunt",
      items: [
        { to: "/app", label: "Dashboard", icon: <Gauge />, end: true },
        { to: "/app/discover", label: "Discover", icon: <Radar /> },
        { to: "/app/actions", label: "Action center", icon: <Zap />, badge: actions },
        { to: "/app/tracker", label: "Tracker", icon: <KanbanSquare /> },
        { to: "/app/calendar", label: "Calendar", icon: <CalendarDays /> },
      ],
    },
    {
      title: "Career",
      items: [
        { to: "/app/profile", label: "Career profile", icon: <UserRound /> },
        { to: "/app/resumes", label: "Resume library", icon: <FileText /> },
        { to: "/app/preferences", label: "Job preferences", icon: <SlidersHorizontal /> },
        { to: "/app/companies", label: "Companies", icon: <Building2 /> },
      ],
    },
    {
      title: "Automation",
      items: [
        { to: "/app/automation", label: "Automation", icon: <Bot /> },
        { to: "/app/emails", label: "E-mails", icon: <Mail /> },
        { to: "/app/integrations", label: "Integrations", icon: <Plug /> },
      ],
    },
    {
      title: "Insights",
      items: [
        { to: "/app/analytics", label: "Analytics", icon: <BarChart3 /> },
        { to: "/app/skills", label: "Skill gaps", icon: <Target /> },
        { to: "/app/activity", label: "Activity log", icon: <Activity /> },
      ],
    },
  ];
  if (user?.is_admin) groups.push({ title: "System", items: [{ to: "/app/admin", label: "Admin panel", icon: <Shield /> }] });

  return (
    <div className="min-h-screen lg:pl-[264px]">
      {/* desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[264px] flex-col border-r border-white/[0.05] bg-ink-900/85 backdrop-blur-xl lg:flex">
        <Sidebar groups={groups} />
      </aside>
      {/* mobile drawer */}
      {drawer && (
        <div className="fixed inset-0 z-[70] lg:hidden">
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={() => setDrawer(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-[82%] max-w-[300px] animate-slide-in flex-col border-r border-white/10 bg-ink-900">
            <button className="absolute right-3 top-4 rounded-lg p-1.5 text-zinc-400 hover:bg-white/5" onClick={() => setDrawer(false)} aria-label="Close menu">
              <X className="h-5 w-5" />
            </button>
            <Sidebar groups={groups} />
          </aside>
        </div>
      )}
      <TopBar onMenu={() => setDrawer(true)} notifs={notifs} />
      <main className="mx-auto w-full max-w-[1440px] px-4 pb-28 pt-5 sm:px-6 lg:px-8 lg:pb-12">
        <Outlet />
      </main>
      <MobileNav actions={actions} onMore={() => setDrawer(true)} />
    </div>
  );
}

function Sidebar({ groups }: { groups: { title: string; items: NavItem[] }[] }) {
  const { user } = useAuth();
  const logout = useLogout();
  return (
    <>
      <div className="flex h-16 shrink-0 items-center px-5">
        <Link to="/app" className="flex items-center gap-2.5">
          <Logo className="h-8 w-8" />
          <span className="font-display text-lg font-bold tracking-tight text-white">Venator</span>
        </Link>
      </div>
      <nav className="flex-1 space-y-4 overflow-y-auto px-3 pb-3 pt-1 [@media(min-height:960px)]:space-y-5">
        {groups.map((g) => (
          <div key={g.title}>
            <div className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-zinc-600">{g.title}</div>
            <div className="space-y-0.5">
              {g.items.map((it) => (
                <NavLink
                  key={it.to}
                  to={it.to}
                  end={it.end}
                  className={({ isActive }) =>
                    cx(
                      "group relative flex items-center gap-3 rounded-xl px-3 py-1.5 text-sm [@media(min-height:960px)]:py-2 font-medium transition",
                      isActive ? "bg-gradient-to-r from-blood-600/20 to-transparent text-white" : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-full bg-blood-500 shadow-[0_0_12px_2px_rgba(248,40,60,.6)]" />}
                      <span className={cx("[&>svg]:h-[18px] [&>svg]:w-[18px]", isActive ? "text-blood-400" : "text-zinc-500 group-hover:text-zinc-300")}>{it.icon}</span>
                      <span className="flex-1">{it.label}</span>
                      {!!it.badge && <span className="rounded-full bg-blood-600 px-1.5 py-0.5 text-[10px] font-bold leading-none text-white shadow-glow">{it.badge}</span>}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="border-t border-white/[0.05] p-3">
        <div className="flex items-center gap-3 rounded-xl px-2 py-2">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full red-gradient font-display text-sm font-bold text-white">{(user?.name || user?.email || "?").slice(0, 1).toUpperCase()}</div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium text-zinc-100">{user?.name}</div>
            <div className="truncate text-xs text-zinc-500">{user?.email}</div>
          </div>
          <Link to="/app/settings" className="rounded-lg p-1.5 text-zinc-500 hover:bg-white/5 hover:text-zinc-200" title="Account settings">
            <Settings className="h-4 w-4" />
          </Link>
          <button onClick={logout} className="rounded-lg p-1.5 text-zinc-500 hover:bg-white/5 hover:text-blood-300" title="Sign out">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </>
  );
}

function TopBar({ onMenu, notifs }: { onMenu: () => void; notifs?: { items: Notif[]; unread: number } }) {
  const nav = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const limits = useQuery({ queryKey: ["limits"], queryFn: () => api.get<Limits>("/api/limits"), refetchInterval: 90_000 });
  const hunt = useMutation({
    mutationFn: () => api.post("/api/hunt"),
    onSuccess: () => {
      toast.success("Hunt started – new matches will appear in Discover within a few minutes.");
      setTimeout(() => qc.invalidateQueries({ queryKey: ["jobs"] }), 60_000);
    },
    onError: (e) => toast.error(e),
  });
  const install = useInstall();
  const L = limits.data;
  return (
    <header className="sticky top-0 z-30 border-b border-white/[0.05] bg-ink-950/75 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-3 px-4 sm:px-6 lg:px-8">
        <button onClick={onMenu} className="rounded-lg p-2 text-zinc-300 hover:bg-white/5 lg:hidden" aria-label="Open menu">
          <Menu className="h-5 w-5" />
        </button>
        <Link to="/app" className="flex items-center gap-2 lg:hidden">
          <Logo className="h-7 w-7" />
        </Link>
        <form
          className="relative hidden max-w-md flex-1 md:block"
          onSubmit={(e) => {
            e.preventDefault();
            nav(`/app/discover?q=${encodeURIComponent(q)}`);
          }}
        >
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search jobs, companies, locations…" className="input h-10 rounded-xl pl-9" />
        </form>
        <div className="flex-1 md:hidden" />
        {L && (
          <Link to="/app/automation" className="hidden items-center gap-2.5 rounded-xl border border-white/[0.06] bg-ink-850 px-3 py-1.5 xl:flex" title="Applications used today / daily limit">
            <Crosshair className="h-4 w-4 text-blood-400" />
            <div className="w-28">
              <div className="flex justify-between text-[10px] uppercase tracking-wider text-zinc-500">
                <span>Today</span>
                <span className="tabular-nums text-zinc-300">{L.today}/{L.daily_limit}</span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-ink-600">
                <div className="h-full rounded-full red-gradient" style={{ width: `${Math.min(100, (L.today / Math.max(1, L.daily_limit)) * 100)}%` }} />
              </div>
            </div>
          </Link>
        )}
        {install.canPrompt && !install.installed && (
          <Button size="sm" variant="ghost" icon={<Download className="h-4 w-4" />} onClick={() => install.prompt()} className="hidden sm:inline-flex">
            Install
          </Button>
        )}
        <Button size="sm" variant="primary" icon={<Radar className="h-4 w-4" />} loading={hunt.isPending} onClick={() => hunt.mutate()}>
          <span className="hidden sm:inline">Hunt now</span>
        </Button>
        <NotificationBell data={notifs} />
      </div>
    </header>
  );
}

function NotificationBell({ data }: { data?: { items: Notif[]; unread: number } }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  const nav = useNavigate();
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const readAll = async () => {
    await api.post("/api/notifications/read", []);
    qc.invalidateQueries({ queryKey: ["notif-count"] });
  };
  const sev: Record<string, string> = { success: "bg-emerald-400", warning: "bg-amber-400", error: "bg-blood-500", info: "bg-sky-400" };
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen(!open)} className="relative rounded-xl p-2.5 text-zinc-300 transition hover:bg-white/5 hover:text-white" aria-label="Notifications">
        <Bell className="h-5 w-5" />
        {!!data?.unread && <span className="absolute right-1.5 top-1.5 flex h-4 min-w-[16px] animate-pulse-ring items-center justify-center rounded-full bg-blood-600 px-1 text-[9px] font-bold text-white">{data.unread > 99 ? "99+" : data.unread}</span>}
      </button>
      {open && (
        <div className="card absolute right-0 top-12 z-50 w-[min(92vw,380px)] animate-fade-up overflow-hidden border-white/10 bg-ink-850 p-0">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
            <span className="font-display text-sm font-semibold text-white">Notifications</span>
            <button onClick={readAll} className="text-xs text-zinc-400 hover:text-blood-300">Mark all read</button>
          </div>
          <div className="max-h-[60vh] overflow-y-auto">
            {!data?.items.length && <div className="px-4 py-10 text-center text-sm text-zinc-500">You're all caught up.</div>}
            {data?.items.map((n) => (
              <button
                key={n.id}
                onClick={async () => {
                  setOpen(false);
                  if (!n.read) api.post("/api/notifications/read", [n.id]).then(() => qc.invalidateQueries({ queryKey: ["notif-count"] }));
                  nav(appLink(n.link));
                }}
                className={cx("flex w-full gap-3 border-b border-white/[0.04] px-4 py-3 text-left transition hover:bg-white/[0.03]", !n.read && "bg-blood-600/[0.04]")}
              >
                <span className={cx("mt-1.5 h-2 w-2 shrink-0 rounded-full", n.read ? "bg-zinc-700" : sev[n.severity] || "bg-sky-400")} />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-zinc-100">{n.title}</span>
                  {n.body && <span className="mt-0.5 line-clamp-2 block text-xs text-zinc-400">{n.body}</span>}
                  <span className="mt-1 block text-[11px] text-zinc-600">{ago(n.created_at)}</span>
                </span>
              </button>
            ))}
          </div>
          <Link to="/app/notifications" onClick={() => setOpen(false)} className="flex items-center justify-center gap-1 py-2.5 text-xs font-medium text-blood-300 hover:bg-white/[0.03]">
            View all <ChevronRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}
    </div>
  );
}

function MobileNav({ actions, onMore }: { actions: number; onMore: () => void }) {
  const items = [
    { to: "/app", label: "Home", icon: <Gauge />, end: true },
    { to: "/app/discover", label: "Discover", icon: <Radar /> },
    { to: "/app/actions", label: "Actions", icon: <Zap />, badge: actions },
    { to: "/app/tracker", label: "Tracker", icon: <KanbanSquare /> },
  ];
  return (
    <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-white/[0.06] bg-ink-900/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden">
      <div className="grid grid-cols-5">
        {items.map((it) => (
          <NavLink key={it.to} to={it.to} end={it.end} className={({ isActive }) => cx("relative flex flex-col items-center gap-1 py-2.5 text-[10px] font-medium", isActive ? "text-blood-400" : "text-zinc-500")}>
            <span className="[&>svg]:h-5 [&>svg]:w-5">{it.icon}</span>
            {it.label}
            {!!it.badge && <span className="absolute right-[22%] top-1.5 h-2 w-2 rounded-full bg-blood-500 shadow-glow" />}
          </NavLink>
        ))}
        <button onClick={onMore} className="flex flex-col items-center gap-1 py-2.5 text-[10px] font-medium text-zinc-500">
          <Menu className="h-5 w-5" />
          More
        </button>
      </div>
    </nav>
  );
}
