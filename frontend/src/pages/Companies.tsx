import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Ban, Building2, CheckCircle2, Eye, Plus, Radar, Search, Star } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { CompanyAvatar } from "../components/jobs";
import { Button, Card, Checkbox, cx, Empty, ErrorBox, Field, Input, Modal, PageHeader, PageLoader, Select, Tabs, Tooltip, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import { ago } from "../lib/format";
import type { Company } from "../lib/types";

const ATS_LABEL: Record<string, string> = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby", smartrecruiters: "SmartRecruiters", workable: "Workable", recruitee: "Recruitee", workday: "Workday", jsonld: "Career page", "": "—" };

export default function Companies() {
  const [tab, setTab] = useState<"mine" | "white" | "black" | "all">("mine");
  const [q, setQ] = useState("");
  const [add, setAdd] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading } = useQuery({
    queryKey: ["companies", q, tab === "all"],
    queryFn: () => api.get<Company[]>(`/api/companies${qs({ q, mine: tab !== "all" })}`),
    placeholderData: keepPreviousData,
  });
  const rows = (data || []).filter((c) => (tab === "white" ? c.list_type === "whitelist" : tab === "black" ? c.list_type === "blacklist" : true));
  const setList = async (c: Company, patch: Partial<{ list_type: string; watch: boolean; company_type: string }>) => {
    try {
      await api.put(`/api/companies/${c.id}/list`, { list_type: c.list_type, watch: c.watch, notes: c.notes, ...patch });
      qc.invalidateQueries({ queryKey: ["companies"] });
      if (patch.list_type) toast.success(patch.list_type === "blacklist" ? `${c.name} blacklisted – never applied to` : patch.list_type === "whitelist" ? `${c.name} whitelisted – ranked first` : `${c.name} reset`);
    } catch (e) { toast.error(e); }
  };
  const all = data || [];
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<Building2 className="h-5 w-5" />} title="Companies" subtitle="Watch career pages directly (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee or any page with job schema). New openings appear within the hour." actions={
        <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setAdd(true)}>Watch a company</Button>
      } />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Tabs value={tab} onChange={setTab} tabs={[
          { value: "mine", label: "Monitored & listed" },
          { value: "white", label: "Whitelist", count: all.filter((c) => c.list_type === "whitelist").length },
          { value: "black", label: "Blacklist", count: all.filter((c) => c.list_type === "blacklist").length },
          { value: "all", label: "All known" },
        ]} />
        <div className="relative ml-auto w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search companies" className="pl-9" />
        </div>
      </div>
      {isLoading ? <PageLoader /> : rows.length === 0 ? (
        <Card><Empty icon={<Building2 className="h-6 w-6" />} title="No companies here" action={<Button variant="primary" onClick={() => setAdd(true)}>Watch a company</Button>}>Paste a careers-page URL and Venator detects the job board behind it.</Empty></Card>
      ) : (
        <Card pad={false}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-sm">
              <thead>
                <tr className="border-b border-white/[0.05] text-left text-[11px] uppercase tracking-wider text-zinc-500">
                  <th className="px-4 py-2.5 font-medium">Company</th>
                  <th className="px-3 py-2.5 font-medium">Source</th>
                  <th className="px-3 py-2.5 font-medium">Type</th>
                  <th className="px-3 py-2.5 font-medium">Open jobs</th>
                  <th className="px-3 py-2.5 font-medium">Health</th>
                  <th className="px-3 py-2.5 font-medium">Watch</th>
                  <th className="px-3 py-2.5 text-right font-medium">List</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.id} className="border-b border-white/[0.03] hover:bg-white/[0.02]">
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2.5">
                        <CompanyAvatar name={c.name} className="h-8 w-8 text-xs" />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 font-medium text-zinc-100">{c.name}{c.list_type === "whitelist" && <Star className="h-3 w-3 fill-amber-400 text-amber-400" />}{c.list_type === "blacklist" && <Ban className="h-3 w-3 text-blood-400" />}</div>
                          {c.careers_url && <a href={c.careers_url} target="_blank" rel="noreferrer" className="block max-w-[260px] truncate text-[11px] text-zinc-500 hover:text-zinc-300">{c.careers_url.replace(/^https?:\/\//, "")}</a>}
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-zinc-400">{ATS_LABEL[c.ats] ?? c.ats}{c.seeded && <span className="ml-1 text-[10px] text-zinc-600">seed</span>}</td>
                    <td className="px-3 py-2.5">
                      <Select value={c.company_type} onChange={(e) => setList(c, { company_type: e.target.value })} className="h-7 w-auto py-0 text-xs">
                        <option value="">—</option><option value="startup">Startup</option><option value="product">Product</option><option value="mnc">MNC</option><option value="service">Service</option>
                      </Select>
                    </td>
                    <td className="px-3 py-2.5">{c.open_jobs > 0 ? <Link to={`/app/discover?company=${encodeURIComponent(c.name)}`} className="tabular-nums text-blood-300 hover:text-blood-200">{c.open_jobs}</Link> : <span className="text-zinc-600">0</span>}</td>
                    <td className="px-3 py-2.5">
                      {!c.ats ? <span className="text-xs text-zinc-600">not monitored</span> : c.consecutive_failures > 0 ? (
                        <Tooltip text={c.last_error || "Failing"}><span className="flex items-center gap-1 text-xs text-amber-300"><AlertTriangle className="h-3.5 w-3.5" />{c.consecutive_failures} fail(s)</span></Tooltip>
                      ) : c.last_ok_at ? (
                        <span className="flex items-center gap-1 text-xs text-emerald-300/90"><CheckCircle2 className="h-3.5 w-3.5" />{ago(c.last_ok_at, true)}</span>
                      ) : <span className="text-xs text-zinc-500">pending</span>}
                    </td>
                    <td className="px-3 py-2.5">
                      <button onClick={() => setList(c, { watch: !c.watch })} className={cx("flex items-center gap-1 rounded-md px-2 py-1 text-xs transition", c.watch ? "bg-blood-600/15 text-blood-200" : "text-zinc-500 hover:text-white")}><Eye className="h-3.5 w-3.5" />{c.watch ? "Watching" : "Watch"}</button>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="inline-flex rounded-lg border border-white/[0.06] p-0.5">
                        {(["whitelist", "neutral", "blacklist"] as const).map((lt) => (
                          <button key={lt} onClick={() => setList(c, { list_type: lt })} className={cx("rounded-md px-2 py-1 text-[11px] transition", c.list_type === lt ? (lt === "blacklist" ? "bg-blood-600 text-white" : lt === "whitelist" ? "bg-amber-500/20 text-amber-200" : "bg-white/10 text-white") : "text-zinc-500 hover:text-zinc-200")}>
                            {lt === "whitelist" ? "Prefer" : lt === "blacklist" ? "Block" : "—"}
                          </button>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      <AddCompany open={add} onClose={() => setAdd(false)} />
    </div>
  );
}

function AddCompany({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [f, setF] = useState({ name: "", careers_url: "", list_type: "whitelist", watch: true, company_type: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [res, setRes] = useState<Company | null>(null);
  const qc = useQueryClient();
  const close = () => { setRes(null); setErr(null); setF({ name: "", careers_url: "", list_type: "whitelist", watch: true, company_type: "" }); onClose(); };
  return (
    <Modal open={open} onClose={close} title="Watch a company" footer={res ? <Button variant="primary" onClick={close}>Done</Button> : (
      <>
        <Button variant="ghost" onClick={close}>Cancel</Button>
        <Button variant="primary" loading={busy} icon={<Radar className="h-4 w-4" />} onClick={async () => {
          setBusy(true); setErr(null);
          try { const c = await api.post<Company>("/api/companies", f); setRes(c); qc.invalidateQueries({ queryKey: ["companies"] }); } catch (e) { setErr(e); } finally { setBusy(false); }
        }}>Detect & add</Button>
      </>
    )}>
      {res ? (
        <div className="space-y-3 text-sm">
          <div className="flex items-center gap-2 text-emerald-300"><CheckCircle2 className="h-5 w-5" />{res.name} added</div>
          {res.ats && res.ats !== "jsonld" ? (
            <p className="text-zinc-300">Detected <b>{ATS_LABEL[res.ats] || res.ats}</b> board <code className="rounded bg-white/5 px-1">{res.ats_token}</code>. Its openings are fetched through the official public API on every hunt.</p>
          ) : res.ats === "jsonld" ? (
            <p className="text-zinc-300">No known ATS found, so the careers page itself will be read for schema.org job postings. If nothing shows up after the next hunt, the page may need JavaScript – add the company's Greenhouse/Lever/Ashby link instead.</p>
          ) : (
            <p className="text-zinc-300">Saved to your lists. Add a careers URL to monitor openings.</p>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <Field label="Careers page URL" hint="e.g. https://boards.greenhouse.io/stripe, https://jobs.lever.co/razorpay or the company's /careers page"><Input value={f.careers_url} onChange={(e) => setF({ ...f, careers_url: e.target.value })} placeholder="https://" /></Field>
          <Field label="Company name" hint="Optional when the URL identifies it"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="List">
              <Select value={f.list_type} onChange={(e) => setF({ ...f, list_type: e.target.value })}><option value="whitelist">Whitelist (prefer)</option><option value="neutral">Neutral</option><option value="blacklist">Blacklist (never apply)</option></Select>
            </Field>
            <Field label="Type">
              <Select value={f.company_type} onChange={(e) => setF({ ...f, company_type: e.target.value })}><option value="">Unknown</option><option value="startup">Startup</option><option value="product">Product-based</option><option value="mnc">MNC</option><option value="service">Service-based</option></Select>
            </Field>
          </div>
          <Checkbox checked={f.watch} onChange={(v) => setF({ ...f, watch: v })} label="Notify me about new openings here" />
          <ErrorBox error={err} />
        </div>
      )}
    </Modal>
  );
}

