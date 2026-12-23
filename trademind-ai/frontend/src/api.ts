import { QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

export type Any = any; // API payloads are validated on the server; the UI treats every field as possibly missing
export const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, refetchOnWindowFocus: true, retry: (n, e: Any) => n < 2 && !(e?.status >= 400 && e?.status < 500) } },
});

// ---- small persisted UI store ----
type UI = { space: "real" | "demo"; theme: "dark" | "light"; side: boolean };
const read = (): UI => ({ space: "real", theme: "dark", side: true, ...JSON.parse(localStorage.getItem("tm-ui") || "{}") });
let ui = read();
const subs = new Set<() => void>();
export const getUI = () => ui;
export function setUI(p: Partial<UI>) {
  const flip = p.space && p.space !== ui.space;
  ui = { ...ui, ...p };
  localStorage.setItem("tm-ui", JSON.stringify(ui));
  document.documentElement.dataset.theme = ui.theme;
  if (flip) qc.clear(); // demo and real data must never be visible together
  subs.forEach((f) => f());
}
export const useUI = () => useSyncExternalStore((f) => (subs.add(f), () => void subs.delete(f)), getUI);

export class ApiError extends Error {
  constructor(public status: number, m: string) { super(m); }
}
export async function api(path: string, o: { method?: string; body?: Any; form?: FormData; raw?: boolean; space?: string } = {}): Promise<Any> {
  let r: Response;
  try {
    r = await fetch("/api" + path, {
      method: o.method || (o.body !== undefined || o.form ? "POST" : "GET"), credentials: "same-origin",
      headers: { "X-Requested-With": "TradeMind", "X-Space": o.space || ui.space, ...(o.body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: o.form || (o.body !== undefined ? JSON.stringify(o.body) : undefined),
    });
  } catch {
    throw new ApiError(0, "Server se connection nahi ho raha. Check karein ki TradeMind server chal raha hai.");
  }
  if (!r.ok) {
    const j = await r.json().catch(() => null);
    const d = j?.detail;
    if (r.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("tm-logout"));
    throw new ApiError(r.status, typeof d === "string" ? d : Array.isArray(d) ? d.map((x: Any) => `${x.loc?.at(-1)}: ${x.msg}`).join("; ") : `Server error (${r.status})`);
  }
  return o.raw ? r.blob() : r.json();
}

/** Query keyed by data space, so real and demo results can never share a cache entry. */
export function useApi(path: string | null, opt: { every?: number; stale?: number } = {}) {
  const { space } = useUI();
  return useQuery<Any, ApiError>({ queryKey: [space, path], queryFn: () => api(path!), enabled: !!path, refetchInterval: opt.every, ...(opt.stale ? { staleTime: opt.stale } : {}) });
}
export function useAct<T = Any>(fn: (x: T) => Promise<Any>, done?: (r: Any, x: T) => void, gone?: string) {
  const q = useQueryClient();
  return useMutation<Any, ApiError, T>({ mutationFn: fn, onSuccess: (r, x) => { q.invalidateQueries({ predicate: (k) => !gone || !k.queryKey.some((v) => typeof v === "string" && v.startsWith(gone)) }); done?.(r, x); } });
}
export async function download(path: string, name: string, o: Any = {}) {
  const b = await api(path, { ...o, raw: true });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(b);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// ---- formatting. null/undefined is always shown as an em dash, never as zero ----
const nf = (d: number) => new Intl.NumberFormat("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
const cache = [nf(0), nf(1), nf(2)];
export const NA = "—";
const bad = (x: Any) => x === null || x === undefined || x === "" || !Number.isFinite(+x);
export const num = (x: Any, d = 2) => (bad(x) ? NA : cache[d].format(+x));
export const inr = (x: Any, d = 2) => (bad(x) ? NA : `${+x < 0 ? "−" : ""}₹${cache[d].format(Math.abs(+x))}`);
export const sgn = (x: Any, d = 2) => (bad(x) ? NA : `${+x > 0 ? "+" : +x < 0 ? "−" : ""}₹${cache[d].format(Math.abs(+x))}`);
export const pct = (x: Any, d = 2) => (bad(x) ? NA : `${+x > 0 ? "+" : +x < 0 ? "−" : ""}${cache[d].format(Math.abs(+x))}%`);
export const short = (x: Any) => {
  if (bad(x)) return NA;
  const a = Math.abs(+x), s = +x < 0 ? "−" : "";
  return a >= 1e7 ? `${s}₹${num(a / 1e7)} Cr` : a >= 1e5 ? `${s}₹${num(a / 1e5)} L` : a >= 1e3 ? `${s}₹${num(a / 1e3, 1)}K` : `${s}₹${num(a, 0)}`;
};
export const vol = (x: Any) => (bad(x) ? NA : +x >= 1e7 ? num(+x / 1e7) + " Cr" : +x >= 1e5 ? num(+x / 1e5) + " L" : num(x, 0));
export const day = (d: Any) => (d ? new Date(String(d).length === 10 ? d + "T00:00:00" : d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }).replaceAll(" ", "\u00a0") : NA);
/** `utc` marks timestamps the server stores in UTC without a suffix. */
export const when = (d: Any, utc = false) => { if (!d) return NA; const s = String(d), z = /T.*([Z]|[+-]\d\d:?\d\d)$/.test(s) || !s.includes("T") ? s : s + (utc ? "Z" : "+05:30"); return new Date(z).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }).replaceAll(" ", "\u00a0"); };
export const tone = (x: Any) => (bad(x) || +x === 0 ? "" : +x > 0 ? "text-up" : "text-down");
export const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
