import clsx from "clsx";
import { Loader2, X } from "lucide-react";
import { createContext, forwardRef, useCallback, useContext, useEffect, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { createPortal } from "react-dom";
import type { Tone } from "../lib/format";

export const cx = clsx;

/* ------------------------------------------------------------------ Button */
type BtnVariant = "primary" | "secondary" | "ghost" | "danger" | "outline";
type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: "xs" | "sm" | "md" | "lg"; loading?: boolean; icon?: ReactNode };

export const Button = forwardRef<HTMLButtonElement, BtnProps>(function Button({ variant = "secondary", size = "md", loading, icon, className, children, disabled, ...rest }, ref) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cx(
        "inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-xl font-medium transition-all duration-150 active:scale-[.98] disabled:pointer-events-none disabled:opacity-50",
        {
          xs: "h-7 px-2.5 text-xs",
          sm: "h-8 px-3 text-xs",
          md: "h-10 px-4 text-sm",
          lg: "h-12 px-6 text-base",
        }[size],
        {
          primary: "red-gradient text-white shadow-[0_8px_24px_-8px_rgba(248,40,60,.7)] hover:brightness-110 hover:shadow-[0_10px_32px_-8px_rgba(248,40,60,.9)]",
          secondary: "border border-white/10 bg-ink-700/80 text-zinc-100 hover:border-white/20 hover:bg-ink-600",
          ghost: "text-zinc-300 hover:bg-white/5 hover:text-white",
          danger: "border border-blood-700/50 bg-blood-950/60 text-blood-200 hover:bg-blood-900/60",
          outline: "border border-blood-600/50 text-blood-200 hover:bg-blood-600/10",
        }[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      {children}
    </button>
  );
});

/* ------------------------------------------------------------------ Inputs */
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={cx("input", className)} {...rest} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...rest }, ref) {
  return <textarea ref={ref} className={cx("input min-h-[90px] resize-y leading-relaxed", className)} {...rest} />;
});

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cx("input cursor-pointer appearance-none bg-[length:16px] bg-[right_10px_center] bg-no-repeat pr-9", className)} style={{ backgroundImage: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23a1a1aa' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")" }} {...rest}>
      {children}
    </select>
  );
}

export function Field({ label, hint, children, className }: { label: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx("block", className)}>
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-zinc-500">{hint}</span>}
    </label>
  );
}

export function Switch({ checked, onChange, disabled, label, description }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label?: ReactNode; description?: ReactNode }) {
  const btn = (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx(
        "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "border-blood-500/60 bg-blood-600 shadow-[0_0_16px_-2px_rgba(248,40,60,.7)]" : "border-white/10 bg-ink-600",
      )}
    >
      <span className={cx("inline-block h-4.5 h-[18px] w-[18px] rounded-full bg-white shadow transition-transform duration-200", checked ? "translate-x-[22px]" : "translate-x-[3px]")} />
    </button>
  );
  if (!label) return btn;
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="min-w-0">
        <div className="text-sm font-medium text-zinc-100">{label}</div>
        {description && <div className="mt-0.5 text-xs leading-relaxed text-zinc-400">{description}</div>}
      </div>
      {btn}
    </div>
  );
}

export function Checkbox({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: ReactNode }) {
  return (
    <label className="flex cursor-pointer items-center gap-2.5 text-sm text-zinc-200">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 cursor-pointer rounded border-white/20 bg-ink-800 accent-blood-600" />
      {label}
    </label>
  );
}

/** Toggle-able pill group (multi select). */
export function Pills<T extends string>({ options, value, onChange, single }: { options: { value: T; label: ReactNode }[]; value: T[]; onChange: (v: T[]) => void; single?: boolean }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button
            key={o.value}
            type="button"
            onClick={() => onChange(single ? [o.value] : on ? value.filter((x) => x !== o.value) : [...value, o.value])}
            className={cx(
              "rounded-full border px-3 py-1.5 text-xs font-medium transition",
              on ? "border-blood-500/70 bg-blood-600/20 text-blood-100 shadow-[0_0_14px_-4px_rgba(248,40,60,.8)]" : "border-white/10 bg-ink-800 text-zinc-400 hover:border-white/20 hover:text-zinc-200",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** Free-text tag list editor. */
export function TagInput({ value, onChange, placeholder, suggestions }: { value: string[]; onChange: (v: string[]) => void; placeholder?: string; suggestions?: string[] }) {
  const [text, setText] = useState("");
  const add = (raw: string) => {
    const parts = raw.split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
    if (!parts.length) return;
    const next = [...value];
    for (const p of parts) if (!next.some((x) => x.toLowerCase() === p.toLowerCase())) next.push(p);
    onChange(next);
    setText("");
  };
  const sugg = (suggestions || []).filter((s) => !value.includes(s) && (!text || s.toLowerCase().includes(text.toLowerCase()))).slice(0, 8);
  return (
    <div>
      <div className="input flex min-h-[44px] flex-wrap items-center gap-1.5 py-1.5">
        {value.map((t) => (
          <span key={t} className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-ink-700 px-2 py-0.5 text-xs text-zinc-200">
            {t}
            <button type="button" onClick={() => onChange(value.filter((x) => x !== t))} className="text-zinc-500 hover:text-blood-300" aria-label={`Remove ${t}`}>
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === ",") {
              e.preventDefault();
              add(text);
            } else if (e.key === "Backspace" && !text && value.length) onChange(value.slice(0, -1));
          }}
          onBlur={() => text && add(text)}
          onPaste={(e) => {
            const t = e.clipboardData.getData("text");
            if (t.includes(",") || t.includes("\n")) {
              e.preventDefault();
              add(t);
            }
          }}
          placeholder={value.length ? "" : placeholder}
          className="min-w-[120px] flex-1 bg-transparent text-sm outline-none placeholder:text-zinc-500"
        />
      </div>
      {sugg.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {sugg.map((s) => (
            <button key={s} type="button" onClick={() => add(s)} className="rounded-md border border-dashed border-white/10 px-2 py-0.5 text-[11px] text-zinc-400 hover:border-blood-500/50 hover:text-blood-200">
              + {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ Display */
const TONES: Record<Tone, string> = {
  red: "border-blood-500/30 bg-blood-500/10 text-blood-200",
  green: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  lime: "border-lime-500/30 bg-lime-500/10 text-lime-300",
  amber: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  orange: "border-orange-500/30 bg-orange-500/10 text-orange-300",
  blue: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  violet: "border-violet-500/30 bg-violet-500/10 text-violet-300",
  zinc: "border-white/10 bg-white/[0.04] text-zinc-300",
};

export function Badge({ tone = "zinc", children, className, icon }: { tone?: Tone; children: ReactNode; className?: string; icon?: ReactNode }) {
  return <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-[11px] font-medium leading-4", TONES[tone], className)}>{icon}{children}</span>;
}

export function Card({ children, className, title, action, subtitle, pad = true }: { children: ReactNode; className?: string; title?: ReactNode; action?: ReactNode; subtitle?: ReactNode; pad?: boolean }) {
  return (
    <section className={cx("card", className)}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 border-b border-white/[0.05] px-5 py-3.5">
          <div className="min-w-0">
            {title && <h3 className="font-display text-[15px] font-semibold tracking-tight text-zinc-100">{title}</h3>}
            {subtitle && <p className="mt-0.5 text-xs text-zinc-500">{subtitle}</p>}
          </div>
          {action && <div className="flex shrink-0 items-center gap-2">{action}</div>}
        </header>
      )}
      <div className={cx(pad && "p-5")}>{children}</div>
    </section>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("h-5 w-5 animate-spin text-blood-500", className)} />;
}

export function PageLoader() {
  return (
    <div className="flex h-[50vh] items-center justify-center">
      <div className="relative h-12 w-12">
        <div className="absolute inset-0 animate-ping rounded-full bg-blood-600/30" />
        <div className="relative flex h-12 w-12 items-center justify-center rounded-full border border-blood-600/50 bg-ink-800">
          <Spinner />
        </div>
      </div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} />;
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {icon && <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-blood-600/30 bg-blood-600/10 text-blood-400">{icon}</div>}
      <h3 className="font-display text-lg font-semibold text-zinc-100">{title}</h3>
      {children && <div className="mt-1.5 max-w-md text-sm leading-relaxed text-zinc-400">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <div className="rounded-xl border border-blood-600/40 bg-blood-950/40 px-4 py-3 text-sm text-blood-200">{error instanceof Error ? error.message : String(error)}</div>;
}

/** Animated circular match score. */
export function ScoreRing({ score, size = 56, stroke = 5, label }: { score: number; size?: number; stroke?: number; label?: string }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, score || 0));
  const color = pct >= 75 ? "#34d399" : pct >= 60 ? "#a3e635" : pct >= 45 ? "#fbbf24" : "#71717a";
  const id = useRef(`g${Math.random().toString(36).slice(2, 8)}`).current;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} title={`Match ${pct.toFixed(0)}%`}>
      <svg width={size} height={size} className="-rotate-90">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={color} />
            <stop offset="100%" stopColor="#e0122a" />
          </linearGradient>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(255,255,255,.07)" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={`url(#${id})`} strokeWidth={stroke} strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} style={{ transition: "stroke-dashoffset .8s cubic-bezier(.2,.8,.2,1)" }} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center leading-none">
        <span className="font-display font-bold text-white" style={{ fontSize: size * 0.3 }}>{Math.round(pct)}</span>
        {label && <span className="mt-0.5 text-[9px] uppercase tracking-wider text-zinc-500">{label}</span>}
      </div>
    </div>
  );
}

/** Horizontal usage meter (application limits etc.). */
export function Meter({ value, max, label, sub, danger = 0.9 }: { value: number; max: number; label?: ReactNode; sub?: ReactNode; danger?: number }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  const hot = max > 0 && value / max >= danger;
  return (
    <div>
      {(label || sub) && (
        <div className="mb-1.5 flex items-baseline justify-between gap-2 text-xs">
          <span className="font-medium text-zinc-300">{label}</span>
          <span className="tabular-nums text-zinc-400">{sub ?? `${value} / ${max}`}</span>
        </div>
      )}
      <div className="h-2 overflow-hidden rounded-full bg-ink-600/80">
        <div className={cx("h-full rounded-full transition-all duration-700", hot ? "bg-gradient-to-r from-amber-400 to-blood-500" : "red-gradient")} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function Stat({ label, value, sub, icon, accent }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; accent?: boolean }) {
  return (
    <div className={cx("card relative overflow-hidden p-4", accent && "border-blood-600/30")}>
      {accent && <div className="pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full bg-blood-600/20 blur-2xl" />}
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wider text-zinc-500">{label}</span>
        {icon && <span className="text-blood-400">{icon}</span>}
      </div>
      <div className="mt-2 font-display text-3xl font-bold tabular-nums tracking-tight text-white">{value}</div>
      {sub && <div className="mt-1 text-xs text-zinc-400">{sub}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange, className }: { tabs: { value: T; label: ReactNode; count?: number }[]; value: T; onChange: (v: T) => void; className?: string }) {
  return (
    <div className={cx("flex gap-1 overflow-x-auto rounded-xl border border-white/[0.06] bg-ink-900/70 p-1", className)}>
      {tabs.map((t) => (
        <button
          key={t.value}
          onClick={() => onChange(t.value)}
          className={cx(
            "flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition",
            value === t.value ? "bg-ink-600 text-white shadow-[inset_0_-2px_0_0_#f8283c]" : "text-zinc-400 hover:bg-white/5 hover:text-zinc-200",
          )}
        >
          {t.label}
          {t.count !== undefined && <span className={cx("rounded-md px-1.5 text-[11px] tabular-nums", value === t.value ? "bg-blood-600/30 text-blood-100" : "bg-white/5 text-zinc-500")}>{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, icon }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="flex min-w-0 items-center gap-3.5">
        {icon && <div className="hidden h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-blood-600/30 bg-gradient-to-br from-blood-600/25 to-transparent text-blood-300 sm:flex">{icon}</div>}
        <div className="min-w-0">
          <h1 className="font-display text-2xl font-bold tracking-tight text-white sm:text-[28px]">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-zinc-400">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ Modal */
export function Modal({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title?: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean | "xl" }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", h);
      document.body.style.overflow = prev;
    };
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-end justify-center p-0 sm:items-center sm:p-4">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <div className={cx("card relative z-10 flex max-h-[92vh] w-full animate-fade-up flex-col rounded-b-none border-white/10 bg-ink-850 sm:rounded-2xl", wide === "xl" ? "sm:max-w-5xl" : wide ? "sm:max-w-3xl" : "sm:max-w-lg")}>
        <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-3.5">
          <h3 className="font-display text-base font-semibold text-white">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/5 hover:text-white" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-white/[0.06] px-5 py-3">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

/* ------------------------------------------------------------------ Toasts */
type ToastT = { id: number; kind: "success" | "error" | "info"; text: string };
const ToastCtx = createContext<(kind: ToastT["kind"], text: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastT[]>([]);
  const push = useCallback((kind: ToastT["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-3), { id, kind, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "error" ? 6500 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      {createPortal(
        <div className="pointer-events-none fixed bottom-20 right-4 z-[100] flex w-[min(92vw,380px)] flex-col gap-2 lg:bottom-6">
          {items.map((t) => (
            <div
              key={t.id}
              className={cx(
                "pointer-events-auto animate-slide-in rounded-xl border px-4 py-3 text-sm shadow-2xl backdrop-blur-md",
                t.kind === "success" && "border-emerald-500/30 bg-emerald-950/80 text-emerald-100",
                t.kind === "error" && "border-blood-500/40 bg-blood-950/90 text-blood-100",
                t.kind === "info" && "border-white/10 bg-ink-750/95 text-zinc-100",
              )}
            >
              {t.text}
            </div>
          ))}
        </div>,
        document.body,
      )}
    </ToastCtx.Provider>
  );
}

export function useToast() {
  const push = useContext(ToastCtx);
  return {
    success: (t: string) => push("success", t),
    error: (e: unknown) => push("error", e instanceof Error ? e.message : String(e)),
    info: (t: string) => push("info", t),
  };
}

/** Confirm dialog hook. */
export function useConfirm() {
  const [state, setState] = useState<{ text: ReactNode; resolve: (v: boolean) => void; danger?: boolean; ok?: string } | null>(null);
  const confirm = (text: ReactNode, opts: { danger?: boolean; ok?: string } = {}) => new Promise<boolean>((resolve) => setState({ text, resolve, ...opts }));
  const node = (
    <Modal open={!!state} onClose={() => (state?.resolve(false), setState(null))} title="Please confirm"
      footer={
        <>
          <Button variant="ghost" onClick={() => (state?.resolve(false), setState(null))}>Cancel</Button>
          <Button variant={state?.danger ? "danger" : "primary"} onClick={() => (state?.resolve(true), setState(null))}>{state?.ok || "Confirm"}</Button>
        </>
      }
    >
      <div className="text-sm leading-relaxed text-zinc-300">{state?.text}</div>
    </Modal>
  );
  return { confirm, node };
}

export function Tooltip({ text, children }: { text: string; children: ReactNode }) {
  return (
    <span className="group relative inline-flex">
      {children}
      <span className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 hidden w-max max-w-[260px] -translate-x-1/2 rounded-lg border border-white/10 bg-ink-700 px-2.5 py-1.5 text-xs leading-snug text-zinc-200 shadow-xl group-hover:block">{text}</span>
    </span>
  );
}

export function Kv({ k, v }: { k: ReactNode; v: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 py-1.5 text-sm">
      <span className="shrink-0 text-zinc-500">{k}</span>
      <span className="min-w-0 text-right text-zinc-200">{v}</span>
    </div>
  );
}
