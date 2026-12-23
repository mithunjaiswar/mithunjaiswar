import { AlertTriangle, ArrowDown, ArrowUp, ChevronDown, Inbox, Loader2, Star, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, NA, num, pct, sgn, tone, useAct, useApi, type Any, type ApiError } from "./api";

export const cx = (...a: Any[]) => a.filter(Boolean).join(" ");

export function Page({ title, sub, actions, children }: { title: string; sub?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  useEffect(() => { document.title = `${title} · TradeMind AI`; }, [title]);
  return (
    <div className="mx-auto w-full max-w-[1720px] space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0"><h1 className="text-xl font-semibold tracking-tight">{title}</h1>{sub && <p className="mt-0.5 max-w-3xl text-[13px] text-mute">{sub}</p>}</div>
        {actions && <div className="noprint flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  );
}
export function Card({ title, sub, right, children, className = "", pad = true }: { title?: ReactNode; sub?: ReactNode; right?: ReactNode; children?: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={cx("flex min-w-0 flex-col rounded-xl border border-line bg-card", className)}>
      {(title || right) && <header className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3.5 pb-2"><div className="min-w-0"><h2 className="text-sm font-semibold">{title}</h2>{sub && <p className="text-xs text-mute">{sub}</p>}</div>{right && <div className="flex flex-wrap items-center gap-2">{right}</div>}</header>}
      <div className={cx("min-h-0 min-w-0 flex-1", pad && (title || right ? "px-4 pb-4" : "p-4"))}>{children}</div>
    </section>
  );
}
export const Grid = ({ children, cols = "sm:grid-cols-2 xl:grid-cols-4", className = "" }: { children: ReactNode; cols?: string; className?: string }) => <div className={cx("grid grid-cols-1 gap-4", cols, className)}>{children}</div>;

export function Stat({ label, value, delta, deltaText, hint, big }: { label: ReactNode; value: ReactNode; delta?: Any; deltaText?: ReactNode; hint?: string; big?: boolean }) {
  return (
    <div className="min-w-0" title={hint}>
      <div className="truncate text-xs text-mute">{label}</div>
      <div className={cx("num truncate font-semibold", big ? "text-2xl" : "text-lg")}>{value}</div>
      {(deltaText !== undefined || delta !== undefined) && <Delta v={delta}>{deltaText}</Delta>}
    </div>
  );
}
export const Tile = (p: Any) => <div className="rounded-xl border border-line bg-card px-4 py-3"><Stat {...p} /></div>;
/** Direction is shown by arrow and sign as well as colour. */
export function Delta({ v, children, d = 2 }: { v: Any; children?: ReactNode; d?: number }) {
  if (v === null || v === undefined) return <span className="num text-xs text-mute">{children ?? NA}</span>;
  return <span className={cx("num inline-flex items-center gap-0.5 text-xs font-medium", !children && "whitespace-nowrap", tone(v) || "text-mute")}>{+v > 0 ? <ArrowUp size={12} aria-hidden /> : +v < 0 ? <ArrowDown size={12} aria-hidden /> : null}{children ?? pct(v, d)}</span>;
}
export const PnL = ({ v, p }: { v: Any; p?: Any }) => <span className={cx("num font-medium whitespace-nowrap", tone(v))}>{sgn(v)}{p !== undefined && p !== null && <span className="ml-1 text-xs opacity-90">({pct(p)})</span>}</span>;

export function Btn({ children, kind = "ghost", busy, className = "", ...p }: Any) {
  const k: Any = { pri: "bg-btn text-white hover:brightness-110 border-transparent", ghost: "border-line bg-raise text-ink hover:border-mute", bare: "border-transparent text-mute hover:text-ink hover:bg-raise", danger: "border-down/50 text-down hover:bg-down/10" };
  return <button type="button" {...p} disabled={p.disabled || busy} className={cx("inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg border px-3 py-1.5 text-[13px] font-medium whitespace-nowrap transition", k[kind], className)}>{busy && <Loader2 size={14} className="animate-spin" />}{children}</button>;
}
export function Badge({ children, tone: t = "mute" }: { children: ReactNode; tone?: "mute" | "up" | "down" | "warn" | "pri" }) {
  const k = { mute: "bg-raise text-mute", up: "bg-up/15 text-up", down: "bg-down/15 text-down", warn: "bg-warn/15 text-warn", pri: "bg-pri/15 text-pri-ink" }[t];
  return <span className={cx("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap", k)}>{children}</span>;
}
export const riskTone = (r?: string): Any => (!r || r.startsWith("Insuff") ? "mute" : r.startsWith("Comp") ? "up" : r.startsWith("Mod") ? "warn" : "down");
export const biasTone = (b?: string): Any => (!b ? "mute" : /bull|positive/i.test(b) ? "up" : /bear|negative/i.test(b) ? "down" : "mute");
export const Risk = ({ r }: { r?: string }) => <Badge tone={riskTone(r)}>{r || "Risk n/a"}</Badge>;

export function Tabs({ tabs, value, onChange, label = "View" }: { tabs: [string, ReactNode][]; value: string; onChange: (v: string) => void; label?: string }) {
  return (
    <div role="tablist" aria-label={label} className="scroll flex max-w-full gap-1 overflow-x-auto rounded-lg border border-line bg-side p-1">
      {tabs.map(([k, l]) => <button key={k} role="tab" type="button" aria-selected={k === value} onClick={() => onChange(k)} className={cx("min-h-7 rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap", k === value ? "bg-raise text-ink" : "text-mute hover:text-ink")}>{l}</button>)}
    </div>
  );
}
export function Field({ label, children, hint }: { label: ReactNode; children: (id: string) => ReactNode; hint?: ReactNode }) {
  const id = useId();
  return <div className="min-w-0"><label htmlFor={id} className="mb-1 block text-xs text-mute">{label}</label>{children(id)}{hint && <p className="mt-1 text-[11px] text-mute">{hint}</p>}</div>;
}
export const Inp = ({ label, hint, onChange, ...p }: Any) => <Field label={label} hint={hint}>{(id) => <input id={id} className="field" {...p} onChange={(e) => onChange(e.target.value)} />}</Field>;
export const Num = (p: Any) => <Inp type="number" inputMode="decimal" step="any" {...p} />;
export const Sel = ({ label, options, onChange, hint, ...p }: Any) => (
  <Field label={label} hint={hint}>{(id) => <select id={id} className="field" {...p} onChange={(e) => onChange(e.target.value)}>{options.map((o: Any) => (Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o} value={o}>{o}</option>))}</select>}</Field>
);
export const Check = ({ label, checked, onChange, disabled }: Any) => <label className={cx("inline-flex items-center gap-2 text-[13px]", disabled && "opacity-50")}><input type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />{label}</label>;

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="flex flex-col items-center justify-center gap-2 px-4 py-8 text-center"><Inbox size={26} className="text-mute" aria-hidden /><p className="font-medium">{title}</p>{children && <div className="max-w-lg text-[13px] text-mute">{children}</div>}{action && <div className="mt-1 flex flex-wrap justify-center gap-2">{action}</div>}</div>;
}
export const Skel = ({ h = 120 }: { h?: number }) => <div className="skel w-full" style={{ height: h }} role="status" aria-label="Loading" />;
export function Err({ e, retry }: { e: ApiError | Error | null; retry?: () => void }) {
  if (!e) return null;
  return <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-down/40 bg-down/10 px-3 py-2 text-[13px]"><AlertTriangle size={16} className="shrink-0 text-down" aria-hidden /><span className="min-w-0 flex-1">{e.message}</span>{retry && <Btn onClick={retry}>Retry</Btn>}</div>;
}
export const Note = ({ children, tone: t = "mute" }: { children: ReactNode; tone?: "mute" | "warn" }) => <p className={cx("rounded-lg px-3 py-2 text-xs", t === "warn" ? "border border-warn/40 bg-warn/10 text-ink" : "bg-raise/60 text-mute")}>{children}</p>;
/** Loading / error / data in one place, so no page can forget a state. */
export function Load({ q, h = 160, children }: { q: Any; h?: number; children: (d: Any) => ReactNode }) {
  if (q.data !== undefined) return <>{q.isError && <Err e={q.error} retry={q.refetch} />}{children(q.data)}</>;
  if (q.isError) return <Err e={q.error} retry={q.refetch} />;
  return <Skel h={h} />;
}

export type Col = { k: string; label: ReactNode; r?: boolean; f?: (row: Any) => ReactNode; sort?: (row: Any) => Any; hide?: string };
export function Table({ cols, rows, keyOf, init, max, empty = "No rows", onRow, label }: { cols: Col[]; rows: Any[]; keyOf?: (r: Any, i: number) => Any; init?: [string, 1 | -1]; max?: number; empty?: string; onRow?: (r: Any) => void; label?: string }) {
  const [s, setS] = useState<[string, 1 | -1] | null>(init || null);
  const [n, setN] = useState(max || 50);
  const sorted = useMemo(() => {
    if (!s) return rows;
    const c = cols.find((x) => x.k === s[0]);
    const g = c?.sort || ((r: Any) => r[s[0]]);
    return [...rows].sort((a, b) => {
      const x = g(a), y = g(b);
      if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1; // missing values always last
      return (typeof x === "string" ? x.localeCompare(String(y)) : x - y) * s[1];
    });
  }, [rows, s, cols]);
  if (!rows.length) return <p className="py-6 text-center text-[13px] text-mute">{empty}</p>;
  return (
    <div className="scroll max-h-[640px] overflow-auto" tabIndex={0} role="region" aria-label={label || "Table"}>
      <table className="t">
        <thead><tr>{cols.map((c) => <th key={c.k} className={cx(c.r && "r", c.hide)} aria-sort={s?.[0] === c.k ? (s[1] > 0 ? "ascending" : "descending") : undefined}>
          {c.label ? <button type="button" className="font-medium hover:text-ink" onClick={() => setS(s?.[0] === c.k ? [c.k, -s[1] as 1 | -1] : [c.k, c.r ? -1 : 1])}>{c.label}{s?.[0] === c.k ? (s[1] > 0 ? " ↑" : " ↓") : ""}</button> : <span className="sr-only">Actions</span>}</th>)}</tr></thead>
        <tbody>{sorted.slice(0, n).map((r, i) => <tr key={keyOf ? keyOf(r, i) : r.id ?? r.symbol ?? i} onClick={onRow && (() => onRow(r))} className={onRow && "cursor-pointer"}>{cols.map((c) => <td key={c.k} className={cx(c.r && "r num", c.hide)}>{c.f ? c.f(r) : r[c.k] ?? NA}</td>)}</tr>)}</tbody>
      </table>
      {sorted.length > n && <div className="py-3 text-center"><Btn onClick={() => setN(n + 100)}>Show more ({sorted.length - n})</Btn></div>}
    </div>
  );
}
export const Sym = ({ s, name }: { s: string; name?: ReactNode }) => <Link to={`/stock/${encodeURIComponent(s)}`} className="group block min-w-0" onClick={(e) => e.stopPropagation()}><span className="font-semibold group-hover:text-pri-ink">{s}</span>{name && <span className="block max-w-52 truncate text-[11px] text-mute">{name}</span>}</Link>;

export function Spark({ data, w = 88, h = 26 }: { data?: Any[]; w?: number; h?: number }) {
  const d = (data || []).filter((x) => x != null);
  if (d.length < 2) return <span className="text-mute">{NA}</span>;
  const lo = Math.min(...d), hi = Math.max(...d), up = d.at(-1) >= d[0];
  const p = d.map((v, i) => `${((i / (d.length - 1)) * (w - 4) + 2).toFixed(1)},${(h - 3 - ((v - lo) / (hi - lo || 1)) * (h - 6)).toFixed(1)}`).join(" ");
  return <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`Trend ${up ? "up" : "down"}, ${num(d[0])} to ${num(d.at(-1))}`} className="inline-block"><polyline points={p} fill="none" stroke={up ? "var(--up)" : "var(--down)"} strokeWidth="1.6" strokeLinejoin="round" /></svg>;
}
export function Meter({ v, max = 100, tone: t = "pri", label }: { v: Any; max?: number; tone?: string; label?: string }) {
  return <div className="h-1.5 w-full overflow-hidden rounded-full bg-raise" role="meter" aria-valuenow={+v || 0} aria-valuemin={0} aria-valuemax={max} aria-label={label || "value"}><div className="h-full rounded-full" style={{ width: `${Math.min(100, Math.max(0, ((+v || 0) / max) * 100))}%`, background: `var(--${t})` }} /></div>;
}
export function Fold({ title, children, open }: { title: ReactNode; children: ReactNode; open?: boolean }) {
  return <details open={open} className="group rounded-lg border border-line"><summary className="flex list-none items-center justify-between gap-2 px-3 py-2 text-[13px] font-medium">{title}<ChevronDown size={16} className="shrink-0 transition group-open:rotate-180" aria-hidden /></summary><div className="border-t border-line px-3 py-3 text-[13px]">{children}</div></details>;
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }} onMouseDown={(e) => e.target === ref.current && onClose()} className={cx("m-auto max-h-[92dvh] w-[calc(100vw-24px)] overflow-y-auto rounded-2xl border border-line bg-card p-0 text-ink backdrop:bg-black/60", wide ? "max-w-4xl" : "max-w-lg")}>
      <div className="flex items-center justify-between border-b border-line px-4 py-3"><h2 className="font-semibold">{title}</h2><button type="button" onClick={onClose} aria-label="Close" className="rounded-md p-1.5 text-mute hover:bg-raise hover:text-ink"><X size={18} /></button></div>
      <div className="p-4">{children}</div>
    </dialog>
  );
}
/** Create/edit form driven by a field list; used for every kind of record. */
export type F = { k: string; label: string; type?: "text" | "number" | "date" | "select" | "area" | "check" | "symbol" | "time"; options?: Any[]; opt?: boolean; hint?: string; show?: (v: Any) => boolean };
export function RecordForm({ path, title, fields, init, onClose, map }: { path: string; title: string; fields: F[]; init: Any; onClose: () => void; map?: (v: Any) => Any }) {
  const [v, setV] = useState<Any>(init);
  const vis = fields.filter((f) => !f.show || f.show(v));
  const m = useAct((x: Any) => api(path + (init.id ? `/${init.id}` : ""), { method: init.id ? "PUT" : "POST", body: x }), onClose);
  const submit = (e: Any) => {
    e.preventDefault();
    const o: Any = {};
    for (const f of vis) o[f.k] = v[f.k] === "" || v[f.k] === undefined ? (f.type === "check" ? false : f.opt ? null : "") : f.type === "number" ? +v[f.k] : v[f.k];
    m.mutate(map ? map(o) : o);
  };
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
        {vis.map((f) => {
          const p = { label: f.label + (f.opt ? " (optional)" : ""), hint: f.hint, value: v[f.k] ?? "", required: !f.opt, onChange: (x: Any) => setV({ ...v, [f.k]: x }) };
          if (f.type === "select") return <Sel key={f.k} {...p} options={f.opt ? [["", "—"], ...f.options!] : f.options} />;
          if (f.type === "check") return <div key={f.k} className="flex items-end pb-2"><Check label={f.label} checked={v[f.k]} onChange={p.onChange} /></div>;
          if (f.type === "area") return <div key={f.k} className="sm:col-span-2"><Field label={p.label}>{(id) => <textarea id={id} rows={4} className="field" value={p.value} onChange={(e) => p.onChange(e.target.value)} />}</Field></div>;
          if (f.type === "symbol") return <SymbolPick key={f.k} {...p} />;
          return f.type === "number" ? <Num key={f.k} {...p} min={0} /> : <Inp key={f.k} {...p} type={f.type || "text"} />;
        })}
        <div className="space-y-3 sm:col-span-2"><Err e={m.error} /><div className="flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn kind="pri" type="submit" busy={m.isPending}>Save</Btn></div></div>
      </form>
    </Modal>
  );
}
export function Confirm({ text, onYes, onClose, yes = "Delete", busy, error }: { text: ReactNode; onYes: () => void; onClose: () => void; yes?: string; busy?: boolean; error?: Any }) {
  return <Modal title="Please confirm" onClose={onClose}><p className="mb-4 text-[13px]">{text}</p><Err e={error} /><div className="mt-3 flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn kind="danger" onClick={onYes} busy={busy}>{yes}</Btn></div></Modal>;
}
export function Del({ path, what }: { path: string; what: string }) {
  const [open, setOpen] = useState(false);
  const m = useAct(() => api(path, { method: "DELETE" }), () => setOpen(false), path);
  return <><Btn kind="bare" aria-label={`Delete ${what}`} title="Delete" className="!px-2" onClick={(e: Any) => { e.stopPropagation(); setOpen(true); }}><X size={15} /></Btn>{open && <Confirm text={`${what} delete karein? Ye wapas nahi aayega.`} onClose={() => setOpen(false)} onYes={() => m.mutate(0)} busy={m.isPending} error={m.error} />}</>;
}

/** Symbol input with suggestions from the NSE list. */
export function SymbolPick({ label = "Stock", value, onChange, required, placeholder = "e.g. RELIANCE", hint, onPick }: Any) {
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  const q = useDebounced(value, 180);
  const r = useApi(open && q ? `/search?q=${encodeURIComponent(q)}` : null);
  const list: Any[] = open && value ? r.data || [] : [];
  const pick = (s: string) => { onChange(s); onPick?.(s); setOpen(false); };
  const lid = useId();
  return (
    <Field label={label} hint={hint}>{(id) => (
      <div className="relative">
        <input id={id} role="combobox" aria-expanded={list.length > 0} aria-controls={lid} aria-autocomplete="list" className="field uppercase placeholder:normal-case" autoComplete="off" value={value} required={required} placeholder={placeholder}
          onChange={(e) => { onChange(e.target.value.toUpperCase()); setOpen(true); setI(0); }} onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => { if (!list.length) { if (e.key === "Enter" && onPick && value) { e.preventDefault(); pick(value); } return; } if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setI((i + (e.key === "ArrowDown" ? 1 : list.length - 1)) % list.length); } if (e.key === "Enter") { e.preventDefault(); pick(list[i].symbol); } if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } }} />
        {list.length > 0 && <ul id={lid} role="listbox" className="scroll absolute z-40 mt-1 max-h-64 w-full min-w-56 overflow-auto rounded-lg border border-line bg-raise py-1 shadow-xl">{list.map((x, k) => <li key={x.symbol} role="option" aria-selected={k === i} onMouseDown={() => pick(x.symbol)} className={cx("cursor-pointer px-3 py-1.5 text-[13px]", k === i && "bg-pri/20")}><b>{x.symbol}</b> <span className="text-xs text-mute">{x.name}</span></li>)}</ul>}
      </div>)}</Field>
  );
}
export function useDebounced<T>(v: T, ms: number) {
  const [x, setX] = useState(v);
  useEffect(() => { const t = setTimeout(() => setX(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return x;
}
export function Watch({ s, on }: { s: string; on?: boolean }) {
  const m = useAct(() => api(`/watchlist/${encodeURIComponent(s)}`, { method: on ? "DELETE" : "PUT" }));
  return <Btn onClick={() => m.mutate(0)} busy={m.isPending} aria-pressed={!!on}><Star size={14} fill={on ? "currentColor" : "none"} className={on ? "text-warn" : ""} />{on ? "In watchlist" : "Watch"}</Btn>;
}

const TC = createContext<(m: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(TC);
export function Toasts({ children }: { children: ReactNode }) {
  const [l, setL] = useState<{ id: number; m: string; bad?: boolean }[]>([]);
  const add = useCallback((m: string, bad?: boolean) => { const id = Date.now() + Math.random(); setL((x) => [...x.slice(-2), { id, m, bad }]); setTimeout(() => setL((x) => x.filter((y) => y.id !== id)), 5000); }, []);
  return <TC.Provider value={add}>{children}<div aria-live="polite" className="pointer-events-none fixed right-4 bottom-20 z-[60] space-y-2 md:bottom-5">{l.map((x) => <div key={x.id} className={cx("max-w-sm rounded-lg border bg-raise px-4 py-2.5 text-[13px] shadow-xl", x.bad ? "border-down" : "border-line")}>{x.m}</div>)}</div></TC.Provider>;
}
/** The assistant's lines use **bold** only; render that without injecting HTML. */
export const Rich = ({ t }: { t: string }) => <>{t.split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? <b key={i}>{x}</b> : x))}</>;
