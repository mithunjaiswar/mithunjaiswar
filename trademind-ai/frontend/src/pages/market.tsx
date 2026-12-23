import { ChevronLeft, ChevronRight, Plus, Search, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, day, inr, NA, num, pct, today, useAct, useApi, type Any } from "../api";
import { bars, Chart, treemap } from "../charts";
import { useQuotes } from "../live";
import { NewsRow, PnLpct } from "../parts";
import { LatestResults } from "./extra";
import { Badge, biasTone, Btn, Card, Check, cx, Del, Empty, Err, Fold, Grid, Inp, Load, Note, Page, RecordForm, Risk, Sel, Spark, Sym, Table, Tabs, Watch, type Col } from "../ui";

const px = (k: string, l: string): Col => ({ k, label: l, r: true, f: (x) => <PnLpct v={x[k]} /> });
const mover: Col[] = [{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} name={x.name} /> }, { k: "price", label: "Price", r: true, f: (x) => num(x.price) }, px("day", "Day"), { k: "vol_ratio", label: "Volume vs avg", r: true, f: (x) => (x.vol_ratio == null ? NA : num(x.vol_ratio, 1) + "×") }, { k: "turnover_cr", label: "Turnover ₹Cr", r: true, f: (x) => num(x.turnover_cr, 0), hide: "hidden sm:table-cell" }];

export function Market() {
  const q = useApi("/market/overview", { every: 60_000 }), wl = useApi("/watchlist"), [t, setT] = useState("gainers");
  const syms = useMemo(() => (wl.data || []).map((x: Any) => x.symbol), [wl.data]), live = useQuotes(syms);
  return (
    <Page title="Live Market" sub={q.data?.feed ? `${q.data.feed.market.label} · ${q.data.feed.provider} · data of ${day(q.data.feed.last_eod)}` : undefined}>
      <Load q={q} h={420}>{(d) => d.empty ? <Card><Empty title="No market data yet" action={<Link to="/settings?tab=health"><Btn kind="pri">Start download</Btn></Link>} /></Card> : <>
        {d.feed.kind === "eod" && <Note tone="warn">Ye NSE ke official closing prices hain, live nahi. Live quotes ke liye INDmoney (free API), Zerodha Kite Connect ka paid data plan ya delayed feed Settings mein on karein. {d.sensex}</Note>}
        <Grid cols="grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">{d.indices.map((i: Any) => <Link key={i.name} to={`/charts/${encodeURIComponent(i.name)}`} className="rounded-xl border border-line bg-card p-4 hover:border-mute"><div className="flex justify-between gap-2"><div><h2 className="text-xs text-mute">{i.name}</h2><p className="num text-xl font-semibold">{num(i.close)}</p><PnLpct v={i.day} /></div><Spark data={i.spark} w={110} h={44} /></div><p className="num mt-2 flex gap-3 text-[11px] text-mute"><span>1W {pct(i.w1)}</span><span>1M {pct(i.m1)}</span><span>1Y {pct(i.y1)}</span>{i.pe && <span>P/E {num(i.pe)}</span>}</p></Link>)}</Grid>
        <div className="grid gap-4 xl:grid-cols-3">
          <Card className="xl:col-span-2" title={`Movers in ${d.universe}`} right={<Tabs label="Movers" value={t} onChange={setT} tabs={[["gainers", "Gainers"], ["losers", "Losers"], ["active", "Unusual volume"]]} />}><Table key={t} label="Movers" cols={mover} rows={d[t]} keyOf={(x) => x.symbol} /></Card>
          <Card title="Market breadth" sub="All NSE equity stocks"><div className="mb-3 grid grid-cols-2 gap-3">{[["Advances", num(d.breadth.advances, 0)], ["Declines", num(d.breadth.declines, 0)], ["Above 200-day avg", num(d.breadth.above200, 1) + "%"], ["Adv / decline", num(d.breadth.ratio)], ["New 52-week highs", num(d.breadth.new_highs, 0)], ["New 52-week lows", num(d.breadth.new_lows, 0)], ["Upper circuits", num(d.circuits.upper, 0)], ["Lower circuits", num(d.circuits.lower, 0)]].map(([a, b]) => <div key={a}><div className="text-xs text-mute">{a}</div><div className="num font-semibold">{b}</div></div>)}</div>
            <Chart h={150} label="Advances minus declines, last 60 sessions" make={bars(d.breadth.history.map((x: Any) => x.d), [{ name: "Advances − declines", data: d.breadth.history.map((x: Any) => x.a - x.x) }], { signed: true, f: (v) => num(v, 0), ax: (v) => num(v, 0) })} table={{ cols: ["Date", "Up", "Down"], rows: [...d.breadth.history].reverse().map((x: Any) => [x.d, x.a, x.x]) }} /></Card>
        </div>
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="Sectors" sub="Latest session"><Chart h={360} label="Sector index change today" onClick={(p) => p.name && (location.href = `/charts/${encodeURIComponent(p.name)}`)} make={(() => { const s = [...d.sectors].filter((x: Any) => x.day != null).sort((a: Any, b: Any) => b.day - a.day); return bars(s.map((x: Any) => x.name), [{ name: "Day %", data: s.map((x: Any) => x.day) }], { signed: true, horiz: true, f: (v) => pct(v), ax: (v) => num(v, 1) + "%" }); })()} table={{ cols: ["Sector", "Day %", "1M %", "1Y %"], rows: d.sectors.map((x: Any) => [x.name, num(x.day), num(x.m1), num(x.y1)]) }} /></Card>
          <Card title="Your watchlist">{wl.data?.length ? <Table label="Watchlist" rows={wl.data} cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} name={x.name} /> }, { k: "price", label: "Price", r: true, f: (x) => num((live[x.symbol] || x.quote)?.price) }, { k: "pct", label: "Day", r: true, f: (x) => <PnLpct v={(live[x.symbol] || x.quote)?.pct} /> }, { k: "spark", label: "30 days", f: (x) => <Spark data={x.spark} /> }, { k: "x", label: "", f: (x) => <Watch s={x.symbol} on /> }]} /> : <Empty title="Watchlist is empty">Kisi bhi stock page par Watch dabayein.</Empty>}</Card>
        </div>
      </>}</Load>
    </Page>
  );
}

export function Heatmap() {
  const q = useApi("/market/heatmap"), [m, setM] = useState("day"), [ind, setInd] = useState(""), nav = useNavigate();
  const cap = { day: 3, w1: 7, m1: 15, y1: 60 }[m]!, rows = (q.data || []).filter((x: Any) => !ind || x.industry === ind), inds = [...new Set<string>((q.data || []).map((x: Any) => x.industry))].sort();
  return (
    <Page title="Market Heatmap" sub="NIFTY 500. Box size is market cap, colour is price change. Click a box to open the stock." actions={<><div className="w-52"><Sel label="Sector" value={ind} onChange={setInd} options={[["", "All sectors"], ...inds.map((x) => [x, x])]} /></div><Tabs label="Period" value={m} onChange={setM} tabs={[["day", "Day"], ["w1", "Week"], ["m1", "Month"], ["y1", "Year"]]} /></>}>
      <Load q={q} h={600}>{() => <Card><div className="mb-2 flex items-center justify-end gap-2 text-[11px] text-mute"><span>−{cap}% or worse</span><span className="h-2 w-40 rounded" style={{ background: "linear-gradient(90deg,var(--down),var(--line),var(--up))" }} /><span>+{cap}% or better</span></div><Chart h={680} label="Market heatmap" make={treemap(rows, m, cap)} onClick={(p) => p.data?.s && nav(`/stock/${encodeURIComponent(p.data.s)}`)} table={{ cols: ["Stock", "Sector", "Market cap ₹Cr", "Change %"], rows: [...rows].sort((a: Any, b: Any) => (b[m] ?? -999) - (a[m] ?? -999)).map((x: Any) => [x.symbol, x.industry, num(x.mcap, 0), num(x[m])]) }} /></Card>}</Load>
    </Page>
  );
}

const FN: Record<string, string> = { price: "Price ₹", mcap_cr: "Market cap ₹Cr", day: "Day %", w1: "1 week %", m1: "1 month %", m3: "3 month %", m6: "6 month %", y1: "1 year %", rsi: "RSI (14)", adx: "ADX (14)", atr_pct: "ATR %", vol_ratio: "Volume ÷ 20-day avg", turnover_cr: "Daily turnover ₹Cr", volatility: "Volatility %", beta: "Beta", max_dd: "Max drawdown %", rs63: "Return vs NIFTY (3m) %", div_yield: "Dividend yield %", from_high: "Below 52-week high %", above_low: "Above 52-week low %", risk_score: "Risk score (0–100)", tech: "Technical score (−100 to 100)", supertrend: "Supertrend (1 up, −1 down)", pe: "P/E", pb: "P/B", roe: "ROE %", roce: "ROCE %", debt_equity: "Debt / equity", profit_cagr: "Profit CAGR %", revenue_cagr: "Revenue CAGR %", op_margin: "Operating margin %", fcf_yield: "FCF yield %", quality: "Quality score" };
const FUND = ["pe", "pb", "roe", "roce", "debt_equity", "profit_cagr", "revenue_cagr", "op_margin", "fcf_yield", "quality"];
const PRE: [string, Any[]][] = [["Uptrend, liquid", [["tech", ">", 30], ["adx", ">", 20], ["turnover_cr", ">", 10]]], ["Oversold", [["rsi", "<", 30]]], ["Near 52-week high", [["from_high", ">", -5], ["vol_ratio", ">", 1.2]]], ["Beats NIFTY", [["rs63", ">", 15], ["y1", ">", 20]]], ["Steadier large caps", [["mcap_cr", ">", 50000], ["volatility", "<", 25]]], ["Dividend 3%+", [["div_yield", ">", 3], ["mcap_cr", ">", 5000]]]];
const obj = (l: Any[]) => l.map(([field, op, value]) => ({ field, op, value }));
export function Screener() {
  const meta = useApi("/screener/meta", { stale: 3e5 }), [f, setF] = useState<Any[]>(obj(PRE[0][1])), [n5, setN5] = useState(true), [inds, setInds] = useState<string[]>([]), [risk, setRisk] = useState<string[]>([]);
  const run = useAct((b: Any) => api("/screener", { body: b }));
  const go = (x = f) => run.mutate({ filters: x.filter((y) => y.value !== "").map((y) => ({ ...y, value: +y.value })), nifty500: n5, industries: inds, risk });
  useEffect(() => { go(); }, [n5, inds, risk]);
  const set = (i: number, p: Any) => setF(f.map((x, j) => (j === i ? { ...x, ...p } : x))), d = run.data;
  const extra: Col[] = (d?.columns || []).filter((k: string) => FN[k] && !["price", "day", "m1", "y1", "mcap_cr", "rsi", "turnover_cr"].includes(k)).map((k: string) => ({ k, label: FN[k], r: true, f: (x: Any) => num(x[k]) }));
  return (
    <Page title="Stock Screener" sub={meta.data ? `${num(meta.data.total, 0)} NSE stocks, recalculated after every market close` : undefined}>
      <Card title="Filters" right={<div className="flex flex-wrap gap-1.5">{PRE.map(([n, l]) => <Btn key={n} onClick={() => { setF(obj(l)); go(obj(l)); }}>{n}</Btn>)}</div>}>
        <form onSubmit={(e) => { e.preventDefault(); go(); }} className="space-y-3">
          {f.map((x, i) => <div key={i} className="flex flex-wrap items-center gap-2">
            <select aria-label="Measure" className="field !w-56" value={x.field} onChange={(e) => set(i, { field: e.target.value })}>{(meta.data?.fields || [x.field]).map((k: string) => <option key={k} value={k}>{FN[k] || k}</option>)}</select>
            <select aria-label="Condition" className="field !w-28" value={x.op} onChange={(e) => set(i, { op: e.target.value })}><option value=">">more than</option><option value="<">less than</option></select>
            <input aria-label="Value" type="number" step="any" className="field !w-28" value={x.value} onChange={(e) => set(i, { value: e.target.value })} />
            <Btn kind="bare" aria-label="Remove filter" onClick={() => setF(f.filter((_, j) => j !== i))}><X size={15} /></Btn>
            {FUND.includes(x.field) && !meta.data?.fundamentals && <span className="text-xs text-warn">Needs fundamentals data (Settings → Data sources)</span>}
          </div>)}
          <div className="flex flex-wrap items-center gap-3"><Btn onClick={() => setF([...f, { field: "rsi", op: ">", value: 50 }])}><Plus size={14} />Add filter</Btn><Btn kind="pri" type="submit" busy={run.isPending}><Search size={14} />Run screen</Btn><Check label="NIFTY 500 only" checked={n5} onChange={setN5} /></div>
          <Fold title={`Sector and risk (${inds.length + risk.length} chosen)`}><div className="flex flex-wrap gap-x-4 gap-y-2">{(meta.data?.industries || []).map((x: string) => <Check key={x} label={x} checked={inds.includes(x)} onChange={(v: boolean) => setInds(v ? [...inds, x] : inds.filter((y) => y !== x))} />)}</div><hr className="my-3 border-line" /><div className="flex flex-wrap gap-x-4 gap-y-2">{(meta.data?.risks || []).map((x: string) => <Check key={x} label={x} checked={risk.includes(x)} onChange={(v: boolean) => setRisk(v ? [...risk, x] : risk.filter((y) => y !== x))} />)}</div></Fold>
        </form>
      </Card>
      <Err e={run.error} />
      {d && <Card title={`${num(d.total, 0)} stocks match`} sub={`Data of ${day(d.date)}${d.missing ? ` · ${num(d.missing, 0)} stocks left out because this data is missing for them` : ""}`}>
        <Table label="Screener results" rows={d.rows} empty="No stock matches all filters. Loosen one of them." cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} name={x.name} /> }, { k: "industry", label: "Sector", hide: "hidden lg:table-cell", f: (x) => x.industry || NA }, { k: "price", label: "Price", r: true, f: (x) => num(x.price) }, px("day", "Day"), px("m1", "1M"), px("y1", "1Y"), { k: "mcap_cr", label: "Mcap ₹Cr", r: true, f: (x) => num(x.mcap_cr, 0) }, { k: "rsi", label: "RSI", r: true, f: (x) => num(x.rsi, 0) }, ...extra, { k: "tech_label", label: "Technical" , f: (x) => <Badge tone={biasTone(x.tech_label)}>{x.tech_label}</Badge>, sort: (x) => x.tech }, { k: "risk", label: "Risk", f: (x) => <Risk r={x.risk} /> }, { k: "spark", label: "30 days", f: (x) => <Spark data={x.spark} />, sort: (x) => x.m1 }]} /></Card>}
    </Page>
  );
}

export function Opportunities() {
  const [sp, setSp] = useSearchParams(), cat = sp.get("cat") || "breakout", [n5, setN5] = useState(true);
  const q = useApi(`/opportunities?cat=${cat}&nifty500=${n5}`), nl = useApi("/new-listings");
  return (
    <Page title="Opportunities" sub="A list of setups to research, never a buy list. Each card shows what would confirm the idea and what would prove it wrong." actions={<Check label="NIFTY 500 only" checked={n5} onChange={setN5} />}>
      <Load q={q} h={400}>{(d) => <>
        <div className="scroll flex gap-2 overflow-x-auto pb-1">{d.categories.map((c: Any) => <button key={c.key} type="button" aria-pressed={c.key === cat} onClick={() => setSp({ cat: c.key })} className={cx("shrink-0 rounded-lg border px-3 py-1.5 text-xs", c.key === cat ? "border-pri bg-pri/15 text-pri-ink" : "border-line text-mute hover:text-ink")}>{c.name} <b className="num">{c.count ?? NA}</b>{c.needs_fundamentals && " · needs fundamentals"}</button>)}<button type="button" aria-pressed={cat === "listings"} onClick={() => setSp({ cat: "listings" })} className={cx("shrink-0 rounded-lg border px-3 py-1.5 text-xs", cat === "listings" ? "border-pri bg-pri/15 text-pri-ink" : "border-line text-mute")}>New listings</button></div>
        {cat === "listings" ? <Listings q={nl} /> : <><Note>{d.note}</Note>
          <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">{d.rows.map((r: Any) => <Research key={r.symbol} r={r} />)}</div>
          {!d.rows.length && <Card><Empty title="Nothing qualifies today">Kabhi kabhi kuch na karna hi sahi hota hai.</Empty></Card>}</>}
      </>}</Load>
    </Page>
  );
}
export const Listings = ({ q }: { q: Any }) => <Card title="Listed in the last 18 months"><Load q={q}>{(l) => <Table label="New listings" rows={l} init={["listed", -1]} cols={[{ k: "symbol", label: "Company", f: (x) => <Sym s={x.symbol} name={x.name} /> }, { k: "listed", label: "Listed", f: (x) => day(x.listed) }, { k: "list_open", label: "First open", r: true, f: (x) => num(x.list_open) }, { k: "price", label: "Price", r: true, f: (x) => num(x.price) }, px("since_open", "Since first open"), px("max_dd", "Worst fall"), { k: "turnover_cr", label: "Turnover ₹Cr", r: true, f: (x) => num(x.turnover_cr, 1) }]} />}</Load></Card>;
export function Research({ r }: { r: Any }) {
  const p = r.plan, li = (l: string[], c: string, s: string) => l.map((x) => <li key={x} className="flex gap-1.5"><span className={c} aria-hidden>{s}</span>{x}</li>);
  return (
    <Card>
      <div className="flex items-start justify-between gap-2"><Sym s={r.symbol} name={r.name} /><div className="text-right"><div className="num font-semibold">{inr(r.price)}</div><PnLpct v={r.day} /></div></div>
      <div className="mt-2 flex flex-wrap gap-1.5"><Badge tone="pri">{r.label}</Badge><Badge>{r.trend}</Badge><Risk r={r.risk} />{r.industry && <Badge>{r.industry}</Badge>}</div>
      <p className="mt-3 text-[13px]">{r.setup.join(" ") || "Koi khaas setup nahi."}</p>
      <div className="mt-2 flex items-center justify-between gap-3 text-xs text-mute"><span>Evidence <b className="num text-ink">{r.checks}</b> · {r.horizon}</span><Spark data={r.spark} /></div>
      {p && <dl className="num mt-3 grid grid-cols-3 gap-2 rounded-lg bg-raise/60 p-3 text-xs">{[["Study zone", `${num(p.entry_low, 1)}–${num(p.entry_high, 1)}`], ["Wrong below", num(p.stop, 1)], ["Risk", num(p.risk_pct, 1) + "%"], ["Level 1", num(p.target1, 1)], ["Level 2", num(p.target2, 1)], ["Reward : risk", num(p.rr, 1)]].map(([a, b]) => <div key={a}><dt className="text-[11px] text-mute">{a}</dt><dd className="font-medium">{b}</dd></div>)}</dl>}
      <div className="mt-3 space-y-2"><Fold title={`For ${r.supporting.length} · against ${r.negative.length} · missing ${r.missing.length}`}><ul className="space-y-1">{li(r.supporting, "text-up", "✓")}{li(r.negative, "text-down", "✕")}{li(r.missing, "text-mute", "?")}</ul></Fold>
        <p className="text-xs"><b>Confirm:</b> {r.confirm}</p><p className="text-xs"><b>Invalid:</b> {r.invalidate}</p><p className="text-xs text-mute">{r.fundamental} · {r.news}</p></div>
      <div className="mt-3 flex flex-wrap gap-2"><Link to={`/risk?symbol=${r.symbol}&entry=${r.price}${p ? `&stop=${p.stop}&target=${p.target1}` : ""}`}><Btn>Position size</Btn></Link><Link to={`/charts/${r.symbol}`}><Btn>Chart</Btn></Link></div>
    </Card>
  );
}

export function News() {
  const [sp, setSp] = useSearchParams(), g = (k: string) => sp.get(k) || "", [t, setT] = useState(g("q"));
  const set = (p: Any) => { const n = Object.fromEntries(sp); Object.assign(n, { page: "" }, p); setSp(Object.fromEntries(Object.entries(n).filter(([, v]) => v)) as Any); };
  const page = +(g("page") || 1), q = useApi(`/news?scope=${g("scope") || "important"}&source=${encodeURIComponent(g("source"))}&category=${g("category")}&sentiment=${g("sentiment")}&q=${encodeURIComponent(g("q"))}&page=${page}`, { every: 120_000 });
  const rf = useAct(() => api("/jobs/news", { body: {} }));
  return (
    <Page title="News Intelligence" sub="NSE, SEBI and RBI filings first, then press headlines. The label says which is which. Effects are possibilities, not predictions." actions={<><Tabs label="Scope" value={g("scope") || "important"} onChange={(v) => set({ scope: v })} tabs={[["important", "Important"], ["mine", "My stocks"], ["all", "Everything"]]} /><Btn onClick={() => rf.mutate(0)} busy={rf.isPending}>Fetch latest</Btn></>}>
      <Err e={rf.error} />
      <Card><form onSubmit={(e) => { e.preventDefault(); set({ q: t }); }} className="grid grid-cols-2 items-end gap-3 lg:grid-cols-[1fr_190px_190px_160px_auto]"><div className="col-span-2 lg:col-span-1"><Inp label="Search headline or symbol" value={t} onChange={setT} /></div><Sel label="Source" value={g("source")} onChange={(v: string) => set({ source: v })} options={[["", "All sources"], ...(q.data?.sources || []).map((x: string) => [x, x])]} /><Sel label="Type" value={g("category")} onChange={(v: string) => set({ category: v })} options={[["", "All types"], ...(q.data?.categories || []).map((x: string) => [x, x.replaceAll("_", " ")])]} /><Sel label="Possible effect" value={g("sentiment")} onChange={(v: string) => set({ sentiment: v })} options={[["", "Any"], ["positive", "Positive"], ["negative", "Negative"], ["neutral", "Neutral"]]} /><Btn type="submit" kind="pri">Search</Btn></form></Card>
      <Card><Load q={q} h={400}>{(d) => d.rows.length ? <>{d.rows.map((n: Any) => <NewsRow key={n.id} n={n} now={d.now} />)}<div className="mt-3 flex items-center justify-center gap-3 text-xs text-mute"><Btn disabled={page < 2} aria-label="Previous page" onClick={() => set({ page: String(page - 1) })}><ChevronLeft size={15} /></Btn>Page {page} of {Math.max(1, Math.ceil(d.total / 30))}<Btn disabled={page * 30 >= d.total} aria-label="Next page" onClick={() => set({ page: String(page + 1) })}><ChevronRight size={15} /></Btn></div></> : <Empty title="No news matches">{g("scope") === "mine" ? "Aapke holdings ya watchlist ke liye abhi koi khabar nahi." : "Filter badal kar dekhein."}</Empty>}</Load></Card>
    </Page>
  );
}

const KN: Any = { board: "Board meeting", dividend: "Dividend", split: "Split", bonus: "Bonus", rights: "Rights", action: "Corporate action", other: "Corporate action", macro: "RBI policy", "corporate action": "Corporate action", "board meeting": "Board meeting", holiday: "Market holiday", custom: "My event" };
export function Calendar() {
  const q = useApi("/calendar"), [k, setK] = useState(""), [mine, setMine] = useState(false), [n5, setN5] = useState(true), [add, setAdd] = useState(false);
  return (
    <Page title="Economic Calendar" sub={q.data?.note} actions={<Btn kind="pri" onClick={() => setAdd(true)}><Plus size={14} />Add event</Btn>}>
      <Load q={q} h={400}>{(d) => { const kinds = [...new Set<string>(d.events.map((e: Any) => e.kind))]; const l = d.events.filter((e: Any) => (!k || e.kind === k) && (!mine || e.mine || !e.symbol) && (!n5 || !e.symbol || e.n500 || e.mine)); const by: Record<string, Any[]> = {}; l.forEach((e: Any) => (by[e.date] ??= []).push(e)); return <>
        <Card><div className="flex flex-wrap items-end gap-4"><div className="w-52"><Sel label="Event type" value={k} onChange={setK} options={[["", "All"], ...kinds.map((x) => [x, KN[x] || x])]} /></div><div className="flex gap-4 pb-2"><Check label="My stocks only" checked={mine} onChange={setMine} /><Check label="NIFTY 500 only" checked={n5} onChange={setN5} /></div></div></Card>
        {Object.entries(by).map(([dt, ev]) => <Card key={dt} title={<>{new Date(dt + "T00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}{dt === today() && <> <Badge tone="pri">Today</Badge></>}</>}><ul className="divide-y divide-line/60">{ev.map((e, i) => <li key={i} className="flex items-center gap-3 py-2 text-[13px]"><span className="w-28 shrink-0"><Badge tone={e.kind === "macro" || e.kind === "holiday" ? "warn" : e.mine ? "pri" : "mute"}>{KN[e.kind] || e.kind}</Badge></span>{e.symbol && <Link className="shrink-0 font-semibold hover:text-pri-ink" to={`/stock/${e.symbol}`}>{e.symbol}</Link>}<span className="min-w-0 flex-1">{e.title}</span><span className="hidden text-[11px] text-mute sm:block">{e.source}</span>{e.id && <Del path={`/calendar/${e.id}`} what={e.title} />}</li>)}</ul></Card>)}
        {!l.length && <Card><Empty title="No events for this filter" /></Card>}</>; }}</Load>
      {add && <RecordForm path="/calendar" title="Add event" init={{ date: today() }} onClose={() => setAdd(false)} fields={[{ k: "date", label: "Date", type: "date" }, { k: "title", label: "Event", hint: "e.g. CPI release, US Fed decision" }]} />}
      <LatestResults />
    </Page>
  );
}
