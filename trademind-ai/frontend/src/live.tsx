import { useEffect, useRef, useSyncExternalStore } from "react";
import type { Any } from "./api";

// One websocket for the whole app: feed status, job progress, and quotes for whatever symbols are on screen.
let state: Any = { feed: null, quotes: {}, jobs: {}, online: false };
const subs = new Set<() => void>(), want = new Map<number, string[]>();
let ws: WebSocket | null = null, retry = 0, timer: Any, id = 0, on = false;
const set = (p: Any) => { state = { ...state, ...p }; subs.forEach((f) => f()); };
const send = () => ws?.readyState === 1 && ws.send(JSON.stringify({ symbols: [...new Set([...want.values()].flat())].slice(0, 100) }));

export function connect() {
  on = true;
  if (ws && ws.readyState < 2) return;
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => { retry = 0; set({ online: true }); send(); };
  ws.onmessage = (e) => { const m = JSON.parse(e.data); set({ feed: m.feed, jobs: m.jobs, quotes: { ...state.quotes, ...m.quotes } }); };
  ws.onclose = (e) => {
    set({ online: false });
    clearTimeout(timer);
    if (e.code === 4401) return window.dispatchEvent(new Event("tm-logout"));
    if (on) timer = setTimeout(connect, Math.min(60_000, 2000 * 2 ** retry++));
  };
}
export function disconnect() { on = false; clearTimeout(timer); ws?.close(); ws = null; state = { feed: null, quotes: {}, jobs: {}, online: false }; }
export const useLive = () => useSyncExternalStore((f) => (subs.add(f), () => void subs.delete(f)), () => state);
export function useQuotes(symbols: string[]) {
  const k = useRef(0), key = symbols.join(",");
  useEffect(() => { k.current ||= ++id; const me = k.current; want.set(me, key ? key.split(",") : []); const t = setTimeout(send, 150); return () => { clearTimeout(t); want.delete(me); }; }, [key]);
  return useLive().quotes;
}
