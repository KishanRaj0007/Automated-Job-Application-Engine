import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BarChart3 } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, ChartCard, DataTable, HBars, INK, Legend, NEUTRAL, SegBar, SERIES, TipContent } from "../components/charts";
import { CompanyAvatar, sourceLabel } from "../components/jobs";
import { Card, cx, Empty, PageHeader, PageLoader, Tabs } from "../components/ui";
import { api } from "../lib/api";
import type { Limits } from "../lib/types";

interface AData {
  monthly: { month: string; applied: number; progressed: number; interviews: number; offers: number; rejected: number }[];
  daily: { day: string; applied: number }[];
  funnel: { stage: string; count: number }[];
  companies: { company: string; applied: number; awaiting: number; assessment: number; interview: number; offered: number; rejected: number; archived: number }[];
  sources: { source: string; count: number }[];
  via: { via: string; count: number }[];
  avg_response_days: number | null;
  by_score: { bucket: string; applied: number; progressed: number }[];
  status_counts: Record<string, number>;
}

const monthLabel = (m: string) => {
  const d = new Date(`${m}-01T00:00:00`);
  return `${d.toLocaleDateString(undefined, { month: "short" })} '${String(d.getFullYear()).slice(2)}`;
};
/** Round an axis maximum up to a clean step so ticks land on even values (0, 10, 20, 30…). */
const niceMax = (v: number) => {
  if (v <= 5) return 5;
  const step = v <= 20 ? 5 : v <= 50 ? 10 : v <= 100 ? 20 : 50;
  return Math.ceil(v / step) * step;
};
const dayLabel = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const STAGE: Record<string, string> = { discovered: "Discovered", applied: "Applied", assessment: "Assessment", interview: "Interview", offered: "Offer" };
const VIA_COLOR: Record<string, string> = { auto: SERIES[0], assisted: SERIES[1], manual: SERIES[2], email: SERIES[3] };
const SPLIT = [
  { key: "awaiting", label: "Awaiting", color: SERIES[1] },
  { key: "assessment", label: "Assessment", color: SERIES[3] },
  { key: "interview", label: "Interview", color: SERIES[2] },
  { key: "offered", label: "Offer", color: SERIES[4] },
  { key: "rejected", label: "Rejected", color: NEUTRAL },
] as const;

export default function Analytics() {
  const [months, setMonths] = useState<"3" | "6" | "12">("6");
  const { data, isLoading, isFetching } = useQuery({ queryKey: ["analytics", months], queryFn: () => api.get<AData>(`/api/analytics?months=${months}`), placeholderData: keepPreviousData });
  const limits = useQuery({ queryKey: ["limits"], queryFn: () => api.get<Limits>("/api/limits") });
  if (isLoading || !data) return <PageLoader />;
  const totals = data.monthly.reduce((a, m) => ({ applied: a.applied + m.applied, progressed: a.progressed + m.progressed, interviews: a.interviews + m.interviews, offers: a.offers + m.offers, rejected: a.rejected + m.rejected }), { applied: 0, progressed: 0, interviews: 0, offers: 0, rejected: 0 });
  const rate = totals.applied ? Math.round((totals.progressed / totals.applied) * 100) : 0;
  const funnelBase = data.funnel.find((f) => f.stage === "applied")?.count || 0;
  const scoreRows = data.by_score.filter((b) => b.applied > 0).map((b) => ({ ...b, rate: Math.round((b.progressed / b.applied) * 100) }));
  const viaTotal = data.via.reduce((a, b) => a + b.count, 0);
  const daily30 = data.daily.reduce((a, d) => a + d.applied, 0);
  const dl = limits.data?.daily_limit || 0;
  const dailyMax = Math.max(...data.daily.map((d) => d.applied), 0);
  const empty = totals.applied === 0 && daily30 === 0;
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<BarChart3 className="h-5 w-5" />} title="Analytics" subtitle="How your search is going – what converts, where responses come from, and which companies answer." />
      <div className="mb-5 flex items-center gap-3">
        <Tabs value={months} onChange={setMonths} tabs={[{ value: "3", label: "3 months" }, { value: "6", label: "6 months" }, { value: "12", label: "12 months" }]} />
        <span className="text-xs text-zinc-500">Scopes every figure below</span>
      </div>
      <div className={cx("space-y-5 transition-opacity", isFetching && "opacity-60")}>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Tile label="Applications" value={totals.applied} />
          <Tile label="Response rate" value={`${rate}%`} sub="moved to assessment, interview or offer" />
          <Tile label="Interviews" value={totals.interviews} />
          <Tile label="Offers" value={totals.offers} />
          <Tile label="Rejections" value={totals.rejected} />
          <Tile label="Avg. first response" value={data.avg_response_days != null ? `${data.avg_response_days} d` : "—"} sub="from applying to first reply" />
        </div>

        {empty ? (
          <Card><Empty icon={<BarChart3 className="h-6 w-6" />} title="No applications in this period yet">Charts fill in as you apply – every figure comes from your real application history.</Empty></Card>
        ) : (
          <>
            <div className="grid gap-5 xl:grid-cols-2">
              <ChartCard title="Applications per day" subtitle={`Last 30 days · ${daily30} total`} table={<DataTable cols={[{ key: "day", label: "Day" }, { key: "applied", label: "Applications", num: true }]} rows={[...data.daily].reverse().map((d) => ({ day: dayLabel(d.day), applied: d.applied }))} />}>
                <div className="h-[240px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.daily} margin={{ top: 16, right: 8, left: -18, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={INK.grid} />
                      <XAxis dataKey="day" {...axisProps} tickFormatter={dayLabel} interval={6} minTickGap={8} />
                      <YAxis {...axisProps} axisLine={false} allowDecimals={false} domain={[0, niceMax(Math.max(dailyMax, dl) * 1.08)]} tickCount={5} />
                      <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<TipContent fmtLabel={dayLabel} />} />
                      {dl > 0 && <ReferenceLine y={dl} stroke={INK.secondary} strokeWidth={1.5} strokeDasharray="6 4" label={{ value: `Daily limit ${dl}`, position: "insideTopRight", fill: INK.secondary, fontSize: 11 }} />}
                      <Bar dataKey="applied" name="applications" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={14} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartCard>

              <ChartCard title="Monthly outcomes" subtitle="Applications sent and how many moved forward" action={<Legend items={[{ label: "Applied", color: SERIES[0] }, { label: "Moved forward", color: SERIES[1] }]} />}
                table={<DataTable cols={[{ key: "m", label: "Month" }, { key: "a", label: "Applied", num: true }, { key: "p", label: "Moved forward", num: true }, { key: "i", label: "Interviews", num: true }, { key: "o", label: "Offers", num: true }, { key: "r", label: "Rejected", num: true }]}
                  rows={data.monthly.map((m) => ({ m: monthLabel(m.month), a: m.applied, p: m.progressed, i: m.interviews, o: m.offers, r: m.rejected }))} />}>
                <div className="h-[240px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.monthly} margin={{ top: 16, right: 8, left: -18, bottom: 0 }} barGap={2}>
                      <CartesianGrid vertical={false} stroke={INK.grid} />
                      <XAxis dataKey="month" {...axisProps} tickFormatter={monthLabel} />
                      <YAxis {...axisProps} axisLine={false} allowDecimals={false} />
                      <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<TipContent fmtLabel={monthLabel} />} />
                      <Bar dataKey="applied" name="applied" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={24} />
                      <Bar dataKey="progressed" name="moved forward" fill={SERIES[1]} radius={[4, 4, 0, 0]} maxBarSize={24} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartCard>
            </div>

            <div className="grid gap-5 xl:grid-cols-3">
              <ChartCard title="Pipeline funnel" subtitle="All time · every job that reached each stage" table={<DataTable cols={[{ key: "s", label: "Stage" }, { key: "c", label: "Jobs", num: true }, { key: "r", label: "Of applied", num: true }]} rows={data.funnel.map((f) => ({ s: STAGE[f.stage], c: f.count, r: f.stage === "discovered" || !funnelBase ? "—" : `${Math.round((f.count / funnelBase) * 100)}%` }))} />}>
                <HBars rows={data.funnel.map((f) => ({ key: f.stage, label: STAGE[f.stage], value: f.count, note: f.stage !== "discovered" && f.stage !== "applied" && funnelBase ? `${Math.round((f.count / funnelBase) * 100)}% of applied` : undefined }))} />
              </ChartCard>

              <ChartCard title="Response rate by match score" subtitle="Does a higher score pay off?" table={<DataTable cols={[{ key: "b", label: "Score" }, { key: "a", label: "Applied", num: true }, { key: "p", label: "Moved forward", num: true }, { key: "r", label: "Rate", num: true }]} rows={scoreRows.map((b) => ({ b: b.bucket, a: b.applied, p: b.progressed, r: `${b.rate}%` }))} />}>
                {scoreRows.length ? (
                  <div className="h-[220px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={scoreRows} margin={{ top: 16, right: 8, left: -18, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={INK.grid} />
                        <XAxis dataKey="bucket" {...axisProps} />
                        <YAxis {...axisProps} axisLine={false} domain={[0, 100]} tickFormatter={(v) => `${v}%`} />
                        <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<TipContent fmtLabel={(l) => `Score ${l}`} fmtValue={(v, _n, p) => `${v}% (${p.progressed} of ${p.applied})`} />} />
                        <Bar dataKey="rate" name="moved forward" fill={SERIES[1]} radius={[4, 4, 0, 0]} maxBarSize={24} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : <p className="text-sm text-zinc-500">Not enough data yet.</p>}
              </ChartCard>

              <ChartCard title="Where applications came from" subtitle="Source of each applied job (a job seen on several boards counts for each)" table={<DataTable cols={[{ key: "s", label: "Source" }, { key: "c", label: "Jobs", num: true }]} rows={data.sources.map((s) => ({ s: sourceLabel(s.source), c: s.count }))} />}>
                {data.sources.length ? <HBars rows={data.sources.slice(0, 8).map((s) => ({ key: s.source, label: sourceLabel(s.source), value: s.count }))} /> : <p className="text-sm text-zinc-500">{totals.applied ? "No job board recorded for these applications." : "No applications yet."}</p>}
                {viaTotal > 0 && (
                  <div className="mt-5 border-t border-white/[0.05] pt-4">
                    <div className="mb-2 text-xs text-zinc-400">How you applied</div>
                    <SegBar tall parts={data.via.map((v) => ({ label: v.via, value: v.count, color: VIA_COLOR[v.via] || NEUTRAL, dark: v.via === "email" }))} />
                    <div className="mt-2"><Legend items={data.via.map((v) => ({ label: `${v.via} · ${v.count}`, color: VIA_COLOR[v.via] || NEUTRAL }))} /></div>
                  </div>
                )}
              </ChartCard>
            </div>

            <Card title="Company-wise results" subtitle="Every company you applied to, with where each application stands" pad={false}>
              <div className="border-b border-white/[0.05] px-5 py-3"><Legend items={SPLIT.map((s) => ({ label: s.label, color: s.color }))} /></div>
              {data.companies.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-sm">
                    <thead>
                      <tr className="text-left text-[11px] uppercase tracking-wider text-zinc-500">
                        <th className="px-5 py-2 font-medium">Company</th>
                        <th className="px-3 py-2 text-right font-medium">Applied</th>
                        <th className="w-[40%] px-3 py-2 font-medium">Status split</th>
                        <th className="px-3 py-2 text-right font-medium">Interviews</th>
                        <th className="px-5 py-2 text-right font-medium">Offers</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.companies.map((c) => (
                        <tr key={c.company} className="border-t border-white/[0.04] hover:bg-white/[0.02]">
                          <td className="px-5 py-2"><div className="flex items-center gap-2"><CompanyAvatar name={c.company} className="h-6 w-6 text-[9px]" /><span className="truncate text-zinc-200">{c.company}</span></div></td>
                          <td className="px-3 py-2 text-right tabular-nums text-zinc-200">{c.applied}</td>
                          <td className="px-3 py-2"><SegBar parts={SPLIT.map((s) => ({ label: s.label, value: (c as any)[s.key], color: s.color }))} /></td>
                          <td className="px-3 py-2 text-right tabular-nums text-zinc-300">{c.interview}</td>
                          <td className="px-5 py-2 text-right tabular-nums text-zinc-300">{c.offered}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="p-5 text-sm text-zinc-500">No applications yet.</p>}
            </Card>
          </>
        )}
      </div>
    </div>
  );
}

function Tile({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="card p-4">
      <div className="text-xs text-zinc-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-white">{value}</div>
      {sub && <div className="mt-0.5 text-[11px] leading-tight text-zinc-600">{sub}</div>}
    </div>
  );
}
