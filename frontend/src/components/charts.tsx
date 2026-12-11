/* Chart primitives following one visual system: thin marks, 4px rounded
   data-ends, hairline solid grid, text in text tokens (never series colours),
   a tooltip on every mark and a table view for every chart.

   Categorical slots (validated on the #0d0d11 card surface, dark mode):
   red #f8283c · blue #338ced · aqua #00a888 · yellow #d28e05 · violet #9887ef */
import { Table2, BarChart3 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { cx } from "./ui";

export const SERIES = ["#f8283c", "#338ced", "#00a888", "#d28e05", "#9887ef"] as const;
export const NEUTRAL = "#4a4a55"; // de-emphasis / "other"
export const INK = { primary: "#ededf0", secondary: "#8b8b97", grid: "#1f1f27", axis: "#33333d", surface: "#0d0d11" };

export const axisProps = {
  tick: { fill: INK.secondary, fontSize: 11 },
  tickLine: false,
  axisLine: { stroke: INK.axis },
} as const;

export function ChartCard({ title, subtitle, children, table, className, action }: { title: ReactNode; subtitle?: ReactNode; children: ReactNode; table?: ReactNode; className?: string; action?: ReactNode }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <div className={cx("card flex flex-col p-5", className)}>
      <div className="mb-4 flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="font-display text-[15px] font-semibold text-white">{title}</div>
          {subtitle && <div className="mt-0.5 text-xs text-zinc-500">{subtitle}</div>}
        </div>
        {action}
        {table && (
          <button
            onClick={() => setAsTable(!asTable)}
            className="flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-zinc-500 transition hover:bg-white/[0.04] hover:text-zinc-200"
            aria-pressed={asTable}
            title={asTable ? "Show chart" : "Show as table"}
          >
            {asTable ? <BarChart3 className="h-3.5 w-3.5" /> : <Table2 className="h-3.5 w-3.5" />}
            {asTable ? "Chart" : "Table"}
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1">{asTable ? table : children}</div>
    </div>
  );
}

/** Recharts tooltip content: value leads, label follows, series keyed by a short line. */
export function TipContent({ active, payload, label, fmtLabel, fmtValue }: { active?: boolean; payload?: any[]; label?: any; fmtLabel?: (l: any) => string; fmtValue?: (v: number, name: string, p: any) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-white/10 bg-ink-750/95 px-3 py-2 shadow-xl backdrop-blur">
      <div className="mb-1 text-[11px] text-zinc-400">{fmtLabel ? fmtLabel(label) : label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="flex items-center gap-2 text-xs">
          <span className="h-0.5 w-3 rounded-full" style={{ background: p.color || p.payload?.fill }} />
          <span className="font-semibold tabular-nums text-white">{fmtValue ? fmtValue(p.value, p.name, p.payload) : p.value}</span>
          <span className="text-zinc-400">{p.name}</span>
        </div>
      ))}
    </div>
  );
}

export function Legend({ items }: { items: { label: string; color: string; line?: boolean }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-400">
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1.5">
          <span className={i.line ? "h-0.5 w-3 rounded-full" : "h-2.5 w-2.5 rounded-[3px]"} style={{ background: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  );
}

/** Horizontal bars on one baseline: rank or ordered stages. One hue. */
export function HBars({ rows, color = SERIES[0], fmt = (v: number) => v.toLocaleString(), max }: { rows: { label: ReactNode; value: number; note?: ReactNode; key: string; tip?: string }[]; color?: string; fmt?: (v: number) => string; max?: number }) {
  const m = max ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="space-y-2.5">
      {rows.map((r) => {
        const pct = (r.value / m) * 100;
        return (
          <div key={r.key} className="group" tabIndex={0} aria-label={`${r.tip || r.key}: ${fmt(r.value)}`} title={r.tip}>
            <div className="mb-1 flex items-baseline gap-2 text-xs">
              <span className="truncate text-zinc-300">{r.label}</span>
              {r.note && <span className="truncate text-zinc-500">{r.note}</span>}
            </div>
            <div className="flex items-center gap-2">
              <div className="relative h-4 flex-1">
                <div
                  className="absolute inset-y-0 left-0 rounded-r-[4px] transition-[filter] group-hover:brightness-125 group-focus:brightness-125"
                  style={{ width: `${Math.max(pct, r.value > 0 ? 1.5 : 0)}%`, background: color }}
                />
              </div>
              <span className="w-10 shrink-0 text-right text-xs tabular-nums text-zinc-200">{fmt(r.value)}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Segmented bar: one whole split into parts. Thin (8px, no text) or tall (28px, labels inside when they fit). */
export function SegBar({ parts, tall, className }: { parts: { label: string; value: number; color: string; dark?: boolean }[]; tall?: boolean; className?: string }) {
  const total = parts.reduce((a, b) => a + b.value, 0);
  if (!total) return <div className={cx(tall ? "h-7" : "h-2", "rounded-full bg-white/[0.04]", className)} />;
  const vis = parts.filter((p) => p.value > 0);
  return (
    <div className={cx("flex w-full gap-[2px]", tall ? "h-7" : "h-2", className)} role="img" aria-label={vis.map((p) => `${p.label} ${p.value} (${Math.round((p.value / total) * 100)}%)`).join(", ")}>
      {vis.map((p) => {
        const share = (p.value / total) * 100;
        return (
          <div
            key={p.label}
            title={`${p.label}: ${p.value} (${Math.round(share)}%)`}
            className={cx("flex min-w-[3px] items-center overflow-visible transition hover:brightness-125", tall ? "rounded-[4px] px-2" : "rounded-full")}
            style={{ width: `${share}%`, background: p.color }}
          >
            {tall && share >= 12 && <span className={cx("whitespace-nowrap text-[11px] font-semibold", p.dark ? "text-[#0b0b0b]" : "text-white")}>{Math.round(share)}%</span>}
          </div>
        );
      })}
    </div>
  );
}

export function DataTable({ cols, rows }: { cols: { key: string; label: string; num?: boolean }[]; rows: Record<string, ReactNode>[] }) {
  return (
    <div className="max-h-[320px] overflow-auto">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-ink-850">
          <tr className="text-left text-zinc-500">{cols.map((c) => <th key={c.key} className={cx("px-2 py-1.5 font-medium", c.num && "text-right")}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-white/[0.04]">
              {cols.map((c) => <td key={c.key} className={cx("px-2 py-1.5 text-zinc-300", c.num && "text-right tabular-nums")}>{r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
