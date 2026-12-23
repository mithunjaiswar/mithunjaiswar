import { Bell, Bot, ChevronsLeft, ChevronsRight, FlaskConical, Keyboard, LogOut, Menu, Moon, Search, Sun, WifiOff, X } from "lucide-react";
import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, day, qc, setUI, useAct, useApi, useUI, when, type Any } from "./api";
import { connect, disconnect, useLive } from "./live";
import { ALL, NAV } from "./nav";
import { Badge, Btn, cx, Empty, Err, Modal, Skel, useDebounced } from "./ui";
import Auth from "./pages/auth";

const P = (f: () => Promise<Any>, n: string) => lazy(() => f().then((m) => ({ default: m[n] })));
const home = () => import("./pages/home"), mk = () => import("./pages/market"), st = () => import("./pages/stock"), pf = () => import("./pages/portfolio"), tr = () => import("./pages/trading"), mo = () => import("./pages/money"), se = () => import("./pages/settings");
const PAGES: [string, Any][] = [
  ["/", P(home, "Overview")], ["/analyst", P(home, "Analyst")], ["/reports", P(home, "Reports")], ["/market", P(mk, "Market")], ["/heatmap", P(mk, "Heatmap")], ["/screener", P(mk, "Screener")], ["/opportunities", P(mk, "Opportunities")], ["/news", P(mk, "News")], ["/calendar", P(mk, "Calendar")],
  ["/stock", P(st, "StockHome")], ["/stock/:symbol", P(st, "Stock")], ["/technical", P(st, "Technical")], ["/technical/:symbol", P(st, "Technical")], ["/fundamental", P(st, "Fundamental")], ["/fundamental/:symbol", P(st, "Fundamental")],
  ["/charts", lazy(() => import("./pages/charts"))], ["/charts/:symbol", lazy(() => import("./pages/charts"))], ["/academy", lazy(() => import("./pages/academy"))], ["/academy/:key", lazy(() => import("./pages/academy"))],
  ["/portfolio", P(pf, "Portfolio")], ["/holdings", P(pf, "Holdings")], ["/positions", P(pf, "Positions")], ["/pnl", P(pf, "Pnl")],
  ["/risk", P(tr, "RiskPage")], ["/paper", P(tr, "Paper")], ["/strategy", P(tr, "Strategy")], ["/backtest", P(tr, "Backtest")], ["/journal", P(tr, "JournalPage")],
  ["/finance", P(mo, "Finance")], ["/wealth", P(mo, "Wealth")], ["/dividends", P(mo, "Dividends")], ["/ipo", P(mo, "Ipo")], ["/funds", P(mo, "Funds")],
  ["/alerts", P(se, "Alerts")], ["/settings", P(se, "Settings")], ["/broker-finish", P(se, "BrokerFinish")],
];

class Guard extends Component<{ children: ReactNode; k: string }, { e: Error | null }> {
  state = { e: null as Error | null };
  static getDerivedStateFromError(e: Error) { return { e }; }
  componentDidUpdate(p: Any) { if (p.k !== this.props.k && this.state.e) this.setState({ e: null }); }
  render() { return this.state.e ? <Empty title="This page hit an error" action={<Btn kind="pri" onClick={() => location.reload()}>Reload</Btn>}>{this.state.e.message}</Empty> : this.props.children; }
}

export default function App() {
  const [me, setMe] = useState<Any>(null), [err, setErr] = useState<Any>(null);
  const load = () => api("/auth/state").then((x) => { setMe(x); setErr(null); }).catch(setErr);
  useEffect(() => {
    load();
    const f = () => { disconnect(); qc.clear(); load(); };
    addEventListener("tm-logout", f);
    return () => removeEventListener("tm-logout", f);
  }, []);
  useEffect(() => { if (me?.user) { connect(); return disconnect; } }, [me?.user?.email]);
  if (err) return <div className="grid min-h-dvh place-items-center p-6"><div className="w-full max-w-md space-y-3"><Err e={err} retry={load} /></div></div>;
  if (!me) return <div className="p-6"><Skel h={300} /></div>;
  if (!me.user) return <Auth state={me} done={load} />;
  return <Shell me={me} />;
}

function Shell({ me }: { me: Any }) {
  const ui = useUI(), loc = useLocation(), nav = useNavigate(), live = useLive();
  const [menu, setMenu] = useState(false), [find, setFind] = useState(false), [keys, setKeys] = useState(false);
  const main = useRef<HTMLElement>(null);
  useEffect(() => { setMenu(false); scrollTo(0, 0); }, [loc.pathname]);
  useEffect(() => {
    let g = 0;
    const f = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); return setFind(true); }
      if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(el.tagName) || document.querySelector("dialog[open]")) return;
      if (e.key === "/") { e.preventDefault(); setFind(true); }
      else if (e.key === "?") setKeys(true);
      else if (e.key === "[") setUI({ side: !ui.side });
      else if (Date.now() - g < 1200) { const h = ALL.find((x) => x[3] === e.key); if (h) nav(h[0]); g = 0; }
      else if (e.key === "g") g = Date.now();
      else if (e.key === "t") setUI({ theme: ui.theme === "dark" ? "light" : "dark" });
    };
    addEventListener("keydown", f);
    return () => removeEventListener("keydown", f);
  }, [ui]);
  const logout = useAct(() => api("/auth/logout", { body: {} }), () => window.dispatchEvent(new Event("tm-logout")));
  const side = (wide: boolean) => (
    <nav aria-label="Main" className="scroll flex-1 overflow-y-auto px-2 pb-4">
      {NAV.map(([g, items]) => <div key={g} className="mt-3">{g && (wide ? <div className="px-2.5 pb-1 text-[10px] font-semibold tracking-wider text-mute uppercase">{g}</div> : <div className="mx-2 mb-2 border-t border-line" />)}
        {items.map(([to, l, I]) => <NavLink key={to} to={to} end={to === "/"} title={wide ? undefined : l} aria-label={l} className={({ isActive }) => cx("flex min-h-9 items-center gap-2.5 rounded-lg px-2.5 text-[13px]", !wide && "justify-center", isActive ? "bg-pri/15 font-medium text-pri-ink" : "text-mute hover:bg-raise hover:text-ink")}><I size={17} className="shrink-0" aria-hidden />{wide && l}</NavLink>)}</div>)}
    </nav>
  );
  const brand = (wide: boolean) => <Link to="/" className="flex h-14 shrink-0 items-center gap-2.5 px-4"><img src="/icon.svg" alt="" className="h-7 w-7" />{wide && <span className="font-semibold tracking-tight">TradeMind <span className="text-pri-ink">AI</span></span>}</Link>;
  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only z-50 rounded bg-btn px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className={cx("noprint sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-side lg:flex", ui.side ? "w-56" : "w-16")}>
        {brand(ui.side)}{side(ui.side)}
        <button type="button" onClick={() => setUI({ side: !ui.side })} aria-label={ui.side ? "Collapse sidebar" : "Expand sidebar"} className="flex h-10 items-center justify-center border-t border-line text-mute hover:text-ink">{ui.side ? <ChevronsLeft size={17} /> : <ChevronsRight size={17} />}</button>
      </aside>
      {menu && <div className="fixed inset-0 z-50 flex lg:hidden"><div className="flex h-dvh w-64 flex-col border-r border-line bg-side"><div className="flex items-center justify-between pr-3">{brand(true)}<button type="button" aria-label="Close menu" className="p-2 text-mute" onClick={() => setMenu(false)}><X size={20} /></button></div>{side(true)}</div><button type="button" aria-label="Close menu" className="flex-1 bg-black/60" onClick={() => setMenu(false)} /></div>}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="noprint sticky top-0 z-30 flex h-14 items-center gap-1.5 border-b border-line bg-side/95 px-3 backdrop-blur sm:gap-2 sm:px-4">
          <button type="button" aria-label="Open menu" className="rounded-lg p-2 text-mute hover:text-ink lg:hidden" onClick={() => setMenu(true)}><Menu size={20} /></button>
          <button type="button" onClick={() => setFind(true)} aria-label="Search stocks and pages" className="flex h-9 min-w-9 flex-1 items-center gap-2 rounded-lg border border-line bg-bg px-2.5 text-left text-[13px] text-mute hover:border-mute sm:max-w-sm"><Search size={15} className="shrink-0" /><span className="truncate">Search stock or page</span><kbd className="ml-auto hidden rounded border border-line px-1.5 text-[10px] md:block">Ctrl K</kbd></button>
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            <Feed live={live} />
            <button type="button" onClick={() => setUI({ space: ui.space === "demo" ? "real" : "demo" })} aria-pressed={ui.space === "demo"} title="Switch between your real data and the demo portfolio" className={cx("hidden h-9 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium sm:flex", ui.space === "demo" ? "border-warn/60 bg-warn/15 text-warn" : "border-line text-mute hover:text-ink")}><FlaskConical size={14} />{ui.space === "demo" ? "Demo on" : "Demo"}</button>
            <Notes />
            <button type="button" aria-label={`Switch to ${ui.theme === "dark" ? "light" : "dark"} theme`} className="rounded-lg p-2 text-mute hover:text-ink" onClick={() => setUI({ theme: ui.theme === "dark" ? "light" : "dark" })}>{ui.theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}</button>
            <button type="button" aria-label="Keyboard shortcuts" className="hidden rounded-lg p-2 text-mute hover:text-ink xl:block" onClick={() => setKeys(true)}><Keyboard size={18} /></button>
            <button type="button" aria-label={`Log out ${me.user.name}`} title="Log out" className="hidden rounded-lg p-2 text-mute hover:text-ink sm:block" onClick={() => logout.mutate(0)}><LogOut size={17} /></button>
          </div>
        </header>
        {ui.space === "demo" && <DemoBar />}
        <Banner live={live} />
        <main id="main" ref={main} className="min-w-0 flex-1 p-3 pb-24 sm:p-5 lg:pb-8">
          <Guard k={loc.pathname + ui.space}><Suspense fallback={<Skel h={360} />}><Routes>{PAGES.map(([p, C]) => <Route key={p} path={p} element={<C key={ui.space} />} />)}<Route path="*" element={<Navigate to="/" replace />} /></Routes></Suspense></Guard>
          <p className="mt-8 text-center text-[11px] text-mute">Research and education only, not investment advice. Past performance does not guarantee future results. No order is ever sent to a broker.</p>
        </main>
        <nav aria-label="Quick" className="noprint fixed inset-x-0 bottom-0 z-30 flex border-t border-line bg-side pb-[env(safe-area-inset-bottom)] lg:hidden">
          {["/", "/market", "/portfolio", "/analyst", "/finance"].map((p) => { const [to, l, I] = ALL.find((x) => x[0] === p)!; return <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cx("flex min-w-0 flex-1 flex-col items-center gap-0.5 py-2 text-[10px]", isActive ? "text-pri-ink" : "text-mute")}><I size={19} aria-hidden /><span className="truncate">{{ "/market": "Market", "/portfolio": "Portfolio", "/analyst": "AI Analyst", "/finance": "Finance" }[p] || l}</span></NavLink>; })}
        </nav>
      </div>
      {loc.pathname !== "/analyst" && <Link to="/analyst" aria-label="Ask TradeMind Assistant" title="Ask TradeMind Assistant" className="noprint fixed right-5 bottom-5 z-30 hidden h-12 w-12 place-items-center rounded-full bg-btn text-white shadow-lg hover:brightness-110 lg:grid"><Bot size={22} /></Link>}
      {find && <Palette close={() => setFind(false)} />}
      {keys && <Modal title="Keyboard shortcuts" onClose={() => setKeys(false)}><dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-[13px]">{[["Ctrl K or /", "Search"], ["t", "Light / dark theme"], ["[", "Collapse sidebar"], ["?", "This list"], ...ALL.filter((x) => x[3]).map((x) => [`g then ${x[3]}`, x[1]])].map(([a, b]) => <div key={a} className="flex justify-between gap-3"><dt className="text-mute">{b}</dt><dd><kbd className="rounded border border-line bg-raise px-1.5 text-xs">{a}</kbd></dd></div>)}</dl></Modal>}
    </div>
  );
}

function Feed({ live }: { live: Any }) {
  const f = live.feed;
  if (!live.online) return <span className="flex items-center gap-1 text-xs text-warn" title="Connection lost. Retrying."><WifiOff size={15} /><span className="hidden sm:inline">Reconnecting</span></span>;
  if (!f) return null;
  const k = f.kind === "live" ? "Live" : f.kind === "delayed" ? "Delayed" : "End of day";
  return (
    <Link to="/settings?tab=health" title={`Source: ${f.provider}. Last end-of-day data: ${f.last_eod || "none"}`} className="flex items-center gap-2 rounded-lg px-1.5 py-1 text-xs hover:bg-raise">
      <span className={cx("h-2 w-2 shrink-0 rounded-full", f.market.open ? "bg-up" : "bg-mute")} aria-hidden />
      <span className="hidden leading-tight md:block"><span className="block font-medium">{f.market.label}</span><span className="block text-[11px] text-mute">{k} · {day(f.last_eod)}</span></span>
      <span className="md:hidden">{f.market.open ? "Open" : "Closed"}</span>
    </Link>
  );
}
function Banner({ live }: { live: Any }) {
  const f = live.feed, j = live.jobs?.eod;
  if (!f) return null;
  const m = j ? `Market data is downloading: ${j.done}/${j.total} (${j.day}). Pages fill in as it finishes.` : f.no_data ? "No market data yet. Open Settings → Data health and start the download." : f.eod_stale ? `Market data is old: latest ${day(f.last_eod)}, expected ${day(f.expected_eod)}. Time-sensitive signals are paused.` : f.market.open && f.kind === "eod" ? `Market is open, but only end-of-day data (${day(f.last_eod)}) is connected. Prices here are not live, so intraday signals are off.` : null;
  return m ? <div role="status" className="noprint border-b border-warn/40 bg-warn/10 px-4 py-1.5 text-center text-xs">{m}</div> : null;
}
function DemoBar() {
  const s = useApi("/demo/state");
  const m = useAct(() => api("/demo/seed", { body: {} }));
  return <div className="noprint flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-warn/40 bg-warn/15 px-4 py-1.5 text-xs"><span><b>DEMO MODE</b>: imaginary investor and trades at real past NSE prices. Your real data is kept apart.</span><button type="button" className="font-semibold underline" disabled={m.isPending} onClick={() => m.mutate(0)}>{m.isPending ? "Building demo (about 20 seconds)…" : s.data?.seeded ? "Reset demo" : "Create demo data"}</button><button type="button" className="font-semibold underline" onClick={() => setUI({ space: "real" })}>Exit demo</button>{m.error && <span className="text-down">{m.error.message}</span>}</div>;
}
function Notes() {
  const [open, setOpen] = useState(false), nav = useNavigate();
  const q = useApi("/notifications", { every: 60_000 });
  const rd = useAct(() => api("/notifications/read", { body: {} }));
  const n = q.data?.unread || 0;
  return (
    <>
      <button type="button" aria-label={`Notifications, ${n} unread`} className="relative rounded-lg p-2 text-mute hover:text-ink" onClick={() => setOpen(true)}><Bell size={18} />{n > 0 && <span className="absolute top-0.5 right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-down px-1 text-[10px] font-bold text-white">{n > 9 ? "9+" : n}</span>}</button>
      {open && <Modal title="Notifications" onClose={() => { setOpen(false); if (n) rd.mutate(0); }}>
        {q.data?.rows.length ? <ul className="space-y-2">{q.data.rows.map((x: Any) => <li key={x.id}><button type="button" onClick={() => { setOpen(false); if (n) rd.mutate(0); x.link && nav(x.link); }} className="w-full rounded-lg border border-line p-3 text-left hover:bg-raise"><div className="flex items-center gap-2"><b className="text-[13px]">{x.title}</b>{!x.read && <Badge tone="pri">New</Badge>}<span className="ml-auto text-[11px] whitespace-nowrap text-mute">{when(x.at, true)}</span></div>{x.body && <p className="mt-1 text-xs text-mute">{x.body}</p>}</button></li>)}</ul> : <Empty title="No notifications" action={<Link to="/alerts" onClick={() => setOpen(false)}><Btn>Create an alert</Btn></Link>}>Alerts, reports and data problems show up here.</Empty>}
      </Modal>}
    </>
  );
}
function Palette({ close }: { close: () => void }) {
  const [t, setT] = useState(""), [i, setI] = useState(0), nav = useNavigate();
  const d = useDebounced(t, 150), q = useApi(d.trim() ? `/search?q=${encodeURIComponent(d)}` : null);
  const list = useMemo(() => {
    const p = ALL.filter((x) => !t || x[1].toLowerCase().includes(t.toLowerCase())).slice(0, t ? 5 : 8).map((x) => ({ to: x[0], a: x[1], b: "Page" }));
    const s = t ? (q.data || []).map((x: Any) => ({ to: `/stock/${encodeURIComponent(x.symbol)}`, a: x.symbol, b: x.name })) : [];
    return [...s, ...p, ...(t.trim().includes(" ") ? [{ to: `/analyst?q=${encodeURIComponent(t)}`, a: `Ask: “${t}”`, b: "Assistant" }] : [])];
  }, [t, q.data]);
  const go = (x: Any) => { close(); nav(x.to); };
  return (
    <Modal title="Search" onClose={close}>
      <input autoFocus className="field" role="combobox" aria-expanded aria-controls="pal" aria-label="Search stocks and pages" placeholder="Stock name, symbol or page" value={t} onChange={(e) => { setT(e.target.value); setI(0); }} onKeyDown={(e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setI((i + (e.key === "ArrowDown" ? 1 : list.length - 1)) % Math.max(1, list.length)); } if (e.key === "Enter" && list[i]) go(list[i]); }} />
      <ul id="pal" role="listbox" className="mt-3 space-y-0.5">{list.map((x, k) => <li key={x.to + x.a} role="option" aria-selected={k === i} onClick={() => go(x)} onMouseEnter={() => setI(k)} className={cx("flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-[13px]", k === i && "bg-raise")}><b className="whitespace-nowrap">{x.a}</b><span className="truncate text-xs text-mute">{x.b}</span></li>)}</ul>
      {q.isFetching && !list.length && <Skel h={40} />}
    </Modal>
  );
}
