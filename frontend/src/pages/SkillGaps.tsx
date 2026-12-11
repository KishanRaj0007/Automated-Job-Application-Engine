import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenCheck, Check, GraduationCap, Lightbulb, Plus, TrendingUp } from "lucide-react";
import { useState } from "react";
import { ChartCard, DataTable, HBars, SERIES } from "../components/charts";
import { Badge, Button, Card, Empty, PageHeader, PageLoader, Tabs, useToast } from "../components/ui";
import { api } from "../lib/api";
import { titleCase } from "../lib/format";

interface Gap { skill: string; category: string; jobs: number; share: number; partial_jobs: number; suggestion: string; impact: number }
interface GapData { jobs_analysed: number; gaps: Gap[]; strengths: { skill: string; jobs: number }[] }

export default function SkillGaps() {
  const [days, setDays] = useState<"14" | "30" | "90">("30");
  const { data, isLoading } = useQuery({ queryKey: ["skill-gaps", days], queryFn: () => api.get<GapData>(`/api/skill-gaps?days=${days}`) });
  const [added, setAdded] = useState<string[]>([]);
  const qc = useQueryClient();
  const toast = useToast();
  if (isLoading || !data) return <PageLoader />;
  const top = data.gaps.slice(0, 10);
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<GraduationCap className="h-5 w-5" />} title="Skill gap analysis" subtitle={`What the ${data.jobs_analysed} relevant jobs you were matched with ask for that your profile doesn't show yet.`} actions={
        <Tabs value={days} onChange={setDays} tabs={[{ value: "14", label: "14 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }]} />
      } />
      {data.jobs_analysed === 0 ? (
        <Card><Empty icon={<GraduationCap className="h-6 w-6" />} title="No matched jobs in this window">Run a hunt first – gaps are computed from real job descriptions you were matched with.</Empty></Card>
      ) : (
        <div className="space-y-5">
          <div className="grid gap-5 xl:grid-cols-2">
            <ChartCard title="Most requested missing skills" subtitle="Share of your matched jobs that list the skill" table={<DataTable cols={[{ key: "s", label: "Skill" }, { key: "j", label: "Jobs", num: true }, { key: "p", label: "Share", num: true }, { key: "i", label: "Score gain", num: true }]} rows={data.gaps.map((g) => ({ s: g.skill, j: g.jobs, p: `${g.share}%`, i: `+${g.impact}` }))} />}>
              <HBars max={100} fmt={(v) => `${Math.round(v)}%`} rows={top.map((g) => ({ key: g.skill, label: g.skill, value: g.share, note: `${g.jobs} job${g.jobs === 1 ? "" : "s"}`, tip: `${g.skill}: in ${g.jobs} jobs` }))} />
            </ChartCard>
            <ChartCard title="Your strongest skills" subtitle="Skills of yours that matched most often" table={<DataTable cols={[{ key: "s", label: "Skill" }, { key: "j", label: "Jobs", num: true }]} rows={data.strengths.map((g) => ({ s: g.skill, j: g.jobs }))} />}>
              <HBars color={SERIES[2]} rows={data.strengths.slice(0, 10).map((s) => ({ key: s.skill, label: s.skill, value: s.jobs }))} />
            </ChartCard>
          </div>
          <Card title={<span className="flex items-center gap-2"><Lightbulb className="h-4 w-4 text-amber-400" />What to learn next</span>} subtitle="Ranked by demand in jobs that suit you. Once you genuinely have a skill, add it – your feed is re-scored immediately." pad={false}>
            <div className="divide-y divide-white/[0.04]">
              {data.gaps.map((g, i) => (
                <div key={g.skill} className="flex flex-wrap items-start gap-4 px-5 py-4">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/[0.04] font-display text-sm font-semibold text-zinc-400">{i + 1}</div>
                  <div className="min-w-[200px] flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-white">{g.skill}</span>
                      <Badge>{titleCase(g.category || "other")}</Badge>
                      {g.partial_jobs > 0 && <Badge tone="blue">you have something related</Badge>}
                    </div>
                    <p className="mt-1 text-sm text-zinc-400">{g.suggestion}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-5 text-right">
                    <div><div className="text-lg font-semibold text-white">{g.jobs}</div><div className="text-[11px] text-zinc-500">jobs ask</div></div>
                    <div><div className="flex items-center gap-1 text-lg font-semibold text-emerald-300"><TrendingUp className="h-4 w-4" />+{g.impact}</div><div className="text-[11px] text-zinc-500">pts per job</div></div>
                    {added.includes(g.skill) ? (
                      <Badge tone="green" icon={<Check className="h-3 w-3" />}>added</Badge>
                    ) : (
                      <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} title="Only if you really have this skill" onClick={async () => {
                        try { await api.post("/api/profile/skills", { name: g.skill }); setAdded([...added, g.skill]); toast.success(`${g.skill} added – re-scoring`); qc.invalidateQueries({ queryKey: ["profile"] }); } catch (e) { toast.error(e); }
                      }}>I have it</Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Card>
          <p className="flex items-center gap-2 text-xs text-zinc-500"><BookOpenCheck className="h-4 w-4" />Venator never adds a skill to your resume that isn't in your verified career bank.</p>
        </div>
      )}
    </div>
  );
}
