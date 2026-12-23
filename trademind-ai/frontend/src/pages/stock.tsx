import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, day, inr, NA, num, pct, useAct, useApi, vol, type Any } from "../api";
import { bars, Chart } from "../charts";
import { KChart } from "../kchart";
import { useQuotes } from "../live";
import { Fresh, NewsRow, PnLpct } from "../parts";
import { Badge, biasTone, Btn, Card, Empty, Err, Fold, Grid, Load, Meter, Note, Num, Page, Risk, Sym, SymbolPick, Table, Tabs, Tile, Watch } from "../ui";
import { CandleInfo } from "./charts";
import { Research } from "./market";

function Picker({ to, title, sub }: { to: string; title: string; sub: string }) {
  const nav = useNavigate(), [v, setV] = useState(""), wl = useApi("/watchlist"), pf = useApi("/portfolio");
  const go = (s: string) => s && nav(`${to}/${encodeURIComponent(s.trim().toUpperCase())}`);
  const chip = (l: Any[]) => <div className="flex flex-wrap gap-2">{l.map((x) => <Btn key={x.symbol} onClick={() => go(x.symbol)}>{x.symbol}</Btn>)}</div>;
  return (
    <Page title={title} sub={sub}>
      <Card><form onSubmit={(e) => { e.preventDefault(); go(v); }} className="flex max-w-xl items-end gap-2"><div className="flex-1"><SymbolPick label="NSE stock name or symbol" value={v} onChange={setV} onPick={go} /></div><Btn kind="pri" type="submit">Open</Btn></form></Card>
      {pf.data?.holdings?.length > 0 && <Card title="Your holdings">{chip(pf.data.holdings)}</Card>}
      {wl.data?.length > 0 && <Card title="Watchlist">{chip(wl.data)}</Card>}
      <Card title="Large companies">{chip(["RELIANCE", "HDFCBANK", "TCS", "ICICIBANK", "INFY", "SBIN", "ITC", "LT", "BHARTIARTL", "HINDUNILVR"].map((symbol) => ({ symbol })))}</Card>
    </Page>
  );
}
export const StockHome = () => <Picker to="/stock" title="Stock Research" sub="Price, risk, value, fundamentals, news and peers for any NSE stock on one page." />;

export function Stock() {
  const s = useParams().symbol!.toUpperCase(), q = useApi(`/stock/${encodeURIComponent(s)}`), [tab, setTab] = useState("overview");
  const k = useApi(`/candles/${encodeURIComponent(s)}?tf=1d&ind=ema:50,ema:200`), [pick, setPick] = useState<Any>(null), live = useQuotes([s])[s];
  useEffect(() => { setTab("overview"); setPick(null); }, [s]);
  if (q.isError && !q.data) return <Page title={s}><Err e={q.error} retry={q.refetch} /><Link to="/stock"><Btn>Search another stock</Btn></Link></Page>;
  const d = q.data, n = d?.snapshot, qt = live || d?.quote;
  return (
    <Page title={d ? `${d.symbol}` : s} sub={d && <>{d.name}{d.industry && ` · ${d.industry}`} · ISIN {d.isin}{!d.active && <Badge tone="warn">Not traded recently</Badge>}</>} actions={d && <><Watch s={d.symbol} on={d.watched} /><Link to={`/charts/${s}`}><Btn>Full chart</Btn></Link><Link to={`/analyst?q=${encodeURIComponent(`${s} ka analysis batao`)}`}><Btn>Ask assistant</Btn></Link></>}>
      <Load q={q} h={500}>{() => <>
        <div className="flex flex-wrap items-end gap-x-6 gap-y-2"><div><span className="num text-3xl font-semibold">{inr(qt?.price)}</span> <PnLpct v={qt?.pct} /><div><Fresh q={qt} /></div></div><div className="flex flex-wrap gap-1.5"><Risk r={d.risk?.category} />{n && <Badge tone={biasTone(n.tech_label)}>{n.tech_label}</Badge>}{(n?.patterns || []).map((p: string) => <Link key={p} to={`/academy/${p}`}><Badge>{p.replaceAll("_", " ")}</Badge></Link>)}</div></div>
        <Tabs label="Sections" value={tab} onChange={setTab} tabs={[["overview", "Overview"], ["value", "Real value"], ["fund", "Fundamentals"], ["risk", "Risk"], ["news", `News (${d.news.length})`], ["peers", "Peers"], ["div", "Dividends and events"]]} />
        {tab === "overview" && <>
          <Card title="Price, 50 and 200 day averages" sub="Click a candle to understand it"><Load q={k} h={400}>{(c) => <><KChart label={s} candles={c.candles} lines={c.lines} volume bars={170} h={420} pick={pick} onPick={setPick} />{pick && <div className="mt-3 rounded-lg border border-line p-3"><CandleInfo symbol={s} date={String(pick)} tf="1d" onClose={() => setPick(null)} /></div>}</>}</Load></Card>
          {n && <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">{[["1 month", pct(n.m1)], ["3 months", pct(n.m3)], ["1 year", pct(n.y1)], ["Sector, 1 year", pct(n.sector_y1)], ["52-week high", num(n.high52)], ["52-week low", num(n.low52)], ["Market cap", d.mcap_cr ? `₹${num(d.mcap_cr, 0)} Cr` : NA], ["Turnover a day", `₹${num(n.turnover_cr)} Cr`], ["Volume", vol(qt?.volume)], ["Delivery", d.quote?.deliv_pct == null ? NA : num(d.quote.deliv_pct, 1) + "%"], ["Beta", num(n.beta)], ["Dividend yield", n.div_yield == null ? "None in 1 year" : num(n.div_yield) + "%"]].map(([a, b]) => <Tile key={a} label={a} value={b} />)}</div>}
          <div className="grid gap-4 xl:grid-cols-2">{d.research && <Research r={d.research} />}<Card title="Is it cheap or falling for a reason?"><ValueBrief v={d.value} /><Btn className="mt-3" onClick={() => setTab("value")}>Open Real Value Analyzer</Btn></Card></div>
        </>}
        {tab === "value" && <Value d={d} />}
        {tab === "fund" && <Funda d={d} />}
        {tab === "risk" && <RiskPanel r={d.risk} />}
        {tab === "news" && <Card title="News and filings">{d.news.length ? d.news.map((x: Any) => <NewsRow key={x.id} n={x} />) : <Empty title="No recent news stored for this stock" />}</Card>}
        {tab === "peers" && <Card title={`Peers in ${d.industry || "the same sector"}`}><Table label="Peers" rows={d.peers} cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} name={x.name} /> }, { k: "mcap_cr", label: "Mcap ₹Cr", r: true, f: (x) => num(x.mcap_cr, 0) }, { k: "price", label: "Price", r: true, f: (x) => num(x.price) }, { k: "m1", label: "1M", r: true, f: (x) => <PnLpct v={x.m1} /> }, { k: "y1", label: "1Y", r: true, f: (x) => <PnLpct v={x.y1} /> }, { k: "pe", label: "P/E", r: true, f: (x) => num(x.pe) }, { k: "pb", label: "P/B", r: true, f: (x) => num(x.pb) }, { k: "roe", label: "ROE %", r: true, f: (x) => num(x.roe) }, { k: "debt_equity", label: "D/E", r: true, f: (x) => num(x.debt_equity) }, { k: "volatility", label: "Volatility", r: true, f: (x) => num(x.volatility, 1) + "%" }, { k: "risk", label: "Risk", f: (x) => <Risk r={x.risk} /> }]} empty="Peers not known: no sector for this stock" /></Card>}
        {tab === "div" && <div className="grid gap-4 xl:grid-cols-2"><Card title="Dividends" sub="As announced, per share on that date"><Table label="Dividends" rows={d.dividends} keyOf={(x) => x.ex_date + x.purpose} empty="No dividend in the last 5 years" cols={[{ k: "ex_date", label: "Ex-date", f: (x) => day(x.ex_date) }, { k: "amount", label: "₹ per share", r: true, f: (x) => num(x.amount) }, { k: "purpose", label: "Detail" }]} /></Card><Card title="Upcoming events">{d.events.length ? <ul className="space-y-2 text-[13px]">{d.events.map((e: Any, i: number) => <li key={i}><b>{day(e.date)}</b> {e.title}</li>)}</ul> : <p className="text-[13px] text-mute">Nothing announced.</p>}</Card></div>}
        <Note>Not available here: {d.not_available.join(" ")}</Note>
      </>}</Load>
    </Page>
  );
}
const ValueBrief = ({ v }: { v: Any }) => <div className="space-y-2 text-[13px]"><Badge tone={v.verdict === "Insufficient data" ? "warn" : "pri"}>{v.verdict}</Badge><p>{v.why}</p><p className="num text-mute">52-week high se {pct(v.from_high, 1)}, low se {pct(v.above_low, 1)}. 1 saal: stock {pct(v.return_1y, 1)}, sector {pct(v.sector_return_1y, 1)}.</p>{v.near_low_note && <Note tone="warn">{v.near_low_note}</Note>}</div>;

function Value({ d }: { d: Any }) {
  const [sc, setSc] = useState(d.scenarios), [a, setA] = useState<Any>({});
  const m = useAct((x: Any) => api(`/stock/${d.symbol}/valuation`, { body: x }), setSc);
  const def = (k: string) => { const [p, c] = [k.slice(0, k.lastIndexOf("_")), k.slice(k.lastIndexOf("_") + 1)]; return a[k] ?? (p === "growth" || p === "exit_pe" ? d.scenarios.cases[c][p] : d.scenarios.assumptions[k]); };
  const F = (k: string, l: string) => <Num key={k} label={l} value={def(k)} min={-30} onChange={(v: string) => setA({ ...a, [k]: v })} />;
  const v = d.value, li = (t: string, l: string[]) => <div><h3 className="mb-1 text-xs font-semibold text-mute">{t}</h3>{l.length ? <ul className="list-disc space-y-1 pl-4 text-[13px]">{l.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="text-[13px] text-mute">Kuch nahi mila</p>}</div>;
  return (
    <div className="space-y-4">
      <Card title="Real Value Analyzer"><ValueBrief v={v} /><div className="mt-4 grid gap-4 md:grid-cols-3">{li("Undervaluation ke paksh mein", v.evidence_for)}{li("Khilaaf", v.evidence_against)}{li("Aage aur kyun gir sakta hai", v.may_fall)}</div></Card>
      <Card title="Three scenarios" sub={sc.method}>
        {!sc.available && <Note tone="warn">Valuation ke liye company ka profit data chahiye, jo abhi nahi hai. Bina data ke koi value nahi dikhayi ja rahi. Fundamentals tab se data laayein ya CSV import karein.</Note>}
        <div className="my-3 grid gap-3 md:grid-cols-3">{(["bear", "base", "bull"] as const).map((k) => { const c = sc.cases[k]; return <div key={k} className="rounded-lg border border-line p-4"><div className="text-xs text-mute">{{ bear: "Bear case", base: "Base case", bull: "Bull case" }[k]}</div><div className="num text-2xl font-semibold">{inr(c.value, 0)}</div><div className="text-xs">vs price <PnLpct v={c.vs_price} /></div><p className="num mt-2 text-xs text-mute">Growth {num(c.growth, 1)}% · exit P/E {num(c.exit_pe, 1)}{c.dcf != null && ` · DCF ${inr(c.dcf, 0)}`}{c.pe_based != null && ` · P/E method ${inr(c.pe_based, 0)}`}</p></div>; })}</div>
        <form className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-5" onSubmit={(e) => { e.preventDefault(); m.mutate(Object.fromEntries(Object.entries(a).filter(([, x]) => x !== "").map(([k, x]) => [k, +(x as Any)]))); }}>
          {F("discount", "Discount rate %")}{F("terminal", "Terminal growth %")}{F("years", "Years")}{F("growth_bear", "Bear growth %")}{F("growth_base", "Base growth %")}{F("growth_bull", "Bull growth %")}{F("exit_pe_bear", "Bear exit P/E")}{F("exit_pe_base", "Base exit P/E")}{F("exit_pe_bull", "Bull exit P/E")}
          <div className="flex items-end gap-2"><Btn kind="pri" type="submit" busy={m.isPending}>Recalculate</Btn><Btn onClick={() => { setA({}); setSc(d.scenarios); }}>Reset</Btn></div></form>
        <div className="mt-3"><Err e={m.error} /></div><p className="mt-2 text-xs text-mute">Growth source: {sc.assumptions.growth_source}. Ye aapke assumptions ka nateeja hai, price target nahi.</p>
      </Card>
      {sc.sensitivity && <Card title="Sensitivity" sub="Value per share when growth and discount rate change"><div className="scroll overflow-x-auto"><table className="t"><thead><tr><th>Discount ↓ / growth →</th>{sc.sensitivity.growth.map((g: number) => <th key={g} className="r">{num(g, 1)}%</th>)}</tr></thead><tbody>{sc.sensitivity.values.map((r: number[], i: number) => <tr key={i}><td className="num">{num(sc.sensitivity.discount[i], 1)}%</td>{r.map((x, j) => <td key={j} className="r num"><span className={x > v.price ? "text-up" : "text-down"}>{x > v.price ? "▲" : "▼"} {inr(x, 0)}</span></td>)}</tr>)}</tbody></table></div><p className="mt-2 text-xs text-mute">▲ price {inr(v.price)} se upar, ▼ neeche</p></Card>}
    </div>
  );
}

function RiskPanel({ r }: { r: Any }) {
  return <Card title="Risk classification" sub={r.note}><div className="mb-4 flex flex-wrap items-center gap-3"><Risk r={r.category} />{r.score != null && <span className="num text-[13px]">Score <b>{r.score}</b>/100, data coverage {r.coverage}%</span>}</div><p className="mb-4 text-[13px]">{r.why}</p>
    <ul className="grid gap-x-8 gap-y-3 md:grid-cols-2">{r.factors.map((f: Any) => <li key={f.name}><div className="mb-1 flex justify-between gap-3 text-[13px]"><span>{f.text}</span><span className="num shrink-0 text-mute">{f.score == null ? "no data" : `${f.score} · weight ${f.weight}`}</span></div>{f.score != null && <Meter v={f.score} tone={f.score > 65 ? "down" : f.score > 35 ? "warn" : "up"} label={f.name} />}</li>)}</ul></Card>;
}

const FM: [string, string, string?][] = [["pe", "P/E"], ["pb", "P/B"], ["peg", "PEG"], ["eps", "EPS ₹"], ["roe", "ROE", "%"], ["roce", "ROCE", "%"], ["roa", "ROA", "%"], ["op_margin", "Operating margin", "%"], ["net_margin", "Net margin", "%"], ["debt_equity", "Debt / equity"], ["interest_coverage", "Interest coverage", "×"], ["current_ratio", "Current ratio"], ["cash_conversion", "Cash conversion", "%"], ["fcf_yield", "FCF yield", "%"], ["revenue_cagr", "Revenue CAGR", "%"], ["profit_cagr", "Profit CAGR", "%"], ["revenue_yoy_q", "Quarter revenue YoY", "%"], ["profit_yoy_q", "Quarter profit YoY", "%"]];
const AMT = new Set(["revenue", "net_income", "ebit", "ebitda", "interest", "total_debt", "equity", "total_assets", "current_liabilities", "current_assets", "cash", "ocf", "capex", "fcf"]);
function Funda({ d }: { d: Any }) {
  const rf = useAct(() => api(`/stock/${d.symbol}/fundamentals/refresh`, { body: {} })), [per, setPer] = useState("annual"), rows: Any[] = d[per] || [], m = d.metrics;
  const keys = Object.keys(d.field_names).filter((k) => rows.some((r) => r[k] != null)), cr = (v: Any) => (v == null ? null : v / 1e7);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2"><Btn onClick={() => rf.mutate(0)} busy={rf.isPending}><RefreshCw size={14} />Refresh fundamentals</Btn><Link to="/settings?tab=import"><Btn>Import CSV</Btn></Link><span className="text-xs text-mute">{d.fund_source.length ? `Source: ${d.fund_source.map((x: Any) => x.source || x).join(", ")}` : "Official free API nahi hai. Yahoo (unofficial) on karein ya CSV import karein."}</span></div>
      <Err e={rf.error} />
      <Grid cols="md:grid-cols-2 xl:grid-cols-4">{Object.entries<Any>(d.assessments).map(([n, a]) => <Card key={n}><div className="flex items-start justify-between"><h3 className="text-[13px] font-medium">{n}</h3><span className="num text-lg font-semibold">{a.score ?? NA}</span></div>{a.score != null && <Meter v={a.score} label={n} tone={a.score > 60 ? "up" : a.score > 35 ? "warn" : "down"} />}<p className="mt-1.5 text-xs text-mute">{a.label} · data {a.coverage}</p><details className="mt-2 text-xs"><summary className="text-pri-ink">How it is scored</summary><ul className="num mt-1.5 space-y-1">{a.parts.map((p: Any) => <li key={p.metric} className="flex justify-between gap-2"><span>{p.metric}</span><span className="text-mute">{num(p.value)} → {p.points == null ? "no data" : `${num(p.points, 0)}/100`}</span></li>)}</ul><p className="mt-1.5 text-mute">{a.logic}</p></details></Card>)}</Grid>
      <Card title="Key ratios" sub={m.basis}><dl className="grid grid-cols-2 gap-x-6 gap-y-3 md:grid-cols-4 xl:grid-cols-6">{FM.map(([k, l, u]) => <div key={k}><dt className="text-xs text-mute">{l}</dt><dd className="num font-medium">{m[k] == null ? NA : num(m[k]) + (u || "")}</dd></div>)}</dl></Card>
      <Card title="Financial statements" sub="₹ crore unless marked" right={<Tabs label="Period" value={per} onChange={setPer} tabs={[["annual", "Annual"], ["quarterly", "Quarterly"]]} />}>{rows.length ? <>
        {["revenue", "net_income"].every((k) => rows.some((r) => r[k] != null)) && <div className="mb-4 grid gap-4 lg:grid-cols-2">{[["revenue", "Revenue"], ["net_income", "Net profit"]].map(([k, l]) => <div key={k}><p className="text-xs text-mute">{l} ₹Cr</p><Chart h={180} tools={false} label={`${l} by period`} make={bars(rows.map((r) => r.period), [{ name: l, data: rows.map((r) => cr(r[k])) }], { f: (v) => num(v, 0) })} /></div>)}</div>}
        <div className="scroll overflow-x-auto"><table className="t"><thead><tr><th>Item</th>{rows.map((r) => <th key={r.period} className="r">{r.period}</th>)}</tr></thead><tbody>{keys.map((k) => <tr key={k}><td>{d.field_names[k]}</td>{rows.map((r) => <td key={r.period} className="r num">{r[k] == null ? NA : AMT.has(k) ? num(cr(r[k]), 0) : num(r[k])}</td>)}</tr>)}</tbody></table></div></> : <Empty title="No financial statements stored">Jab tak data nahi hai, score aur valuation bhi khaali rahenge. Missing data ko zero nahi mana jata.</Empty>}</Card>
    </div>
  );
}
export function Fundamental() {
  const { symbol } = useParams(), q = useApi(symbol ? `/stock/${encodeURIComponent(symbol)}` : null);
  if (!symbol) return <Picker to="/fundamental" title="Fundamental Analysis" sub="Growth, profitability, debt, valuation and governance, scored with visible rules." />;
  return <Page title={`Fundamental Analysis: ${symbol.toUpperCase()}`} sub={q.data?.name} actions={<><Link to="/fundamental"><Btn>Change stock</Btn></Link><Link to={`/stock/${symbol}`}><Btn>Full research</Btn></Link></>}><Load q={q} h={500}>{(d) => <Funda d={d} />}</Load></Page>;
}

export function Technical() {
  const { symbol } = useParams(), q = useApi(symbol ? `/technical/${encodeURIComponent(symbol)}` : null), [tf, setTf] = useState("1d");
  if (!symbol) return <Picker to="/technical" title="Technical Analysis" sub="Trend, momentum, volume and levels on daily, weekly and monthly charts, explained in simple Hinglish." />;
  return (
    <Page title={`Technical Analysis: ${symbol.toUpperCase()}`} sub={q.data && `${q.data.name} · close ${inr(q.data.close)} on ${day(q.data.as_of)}`} actions={<><Link to="/technical"><Btn>Change stock</Btn></Link><Link to={`/charts/${symbol}`}><Btn>Chart</Btn></Link><Link to={`/stock/${symbol}`}><Btn>Full research</Btn></Link></>}>
      <Load q={q} h={500}>{(d) => { if (d.insufficient) return <Card><Empty title="Not enough price history">{d.message || "Kam se kam 60 sessions chahiye."}</Empty></Card>; const T = d.timeframes[tf] || Object.values(d.timeframes)[0] as Any; return <>
        <Grid cols="md:grid-cols-3">{Object.entries<Any>(d.timeframes).map(([k, x]) => <button key={k} type="button" aria-pressed={k === tf} onClick={() => setTf(k)} className={`rounded-xl border bg-card p-4 text-left ${k === tf ? "border-pri" : "border-line"}`}><div className="flex items-center justify-between"><h2 className="text-xs text-mute">{x.name}</h2><Badge tone={biasTone(x.summary.label)}>{x.summary.label}</Badge></div><p className="num mt-1 text-xl font-semibold">{x.summary.score > 0 ? "+" : ""}{x.summary.score}<span className="text-xs font-normal text-mute"> / 100</span></p><p className="text-xs text-mute">{x.summary.bullish} bullish, {x.summary.bearish} bearish, {x.summary.neutral} neutral</p></button>)}</Grid>
        {d.conflicts.length > 0 && <Note tone="warn">{d.conflicts.join(" ")}</Note>}
        <Card title={`${T.name} signals`} sub={d.note}><div className="grid gap-3 lg:grid-cols-2">{T.signals.map((s: Any) => <Fold key={s.name} title={<span className="flex min-w-0 flex-1 flex-wrap items-center gap-2"><b>{s.name}</b><Badge tone={biasTone(s.bias)}>{s.bias}</Badge><span className="num font-normal text-mute">{typeof s.value === "number" ? num(s.value) : s.value}</span></span>}><p>{s.says}</p><p className="mt-2"><b>Confirmation:</b> {s.confirm}</p><p className="mt-1"><b>Kab fail hota hai:</b> {s.fails}</p></Fold>)}</div></Card>
        <div className="grid gap-4 xl:grid-cols-3">
          <Card title="Events">{d.events.length ? <ul className="space-y-2 text-[13px]">{d.events.map((e: Any, i: number) => <li key={i}><Badge tone={biasTone(e.bias)}>{e.kind}</Badge> {e.text}{!e.confirmed && <span className="text-warn"> (unconfirmed)</span>}</li>)}</ul> : <p className="text-[13px] text-mute">No breakout, breakdown or divergence right now.</p>}<p className="num mt-4 text-xs text-mute">ATR {num(d.atr)} ({num(d.atr_pct)}%) · yearly volatility {num(d.volatility, 1)}%</p></Card>
          <Card title="Support and resistance" sub="Price zones tested more than once"><Table label="Zones" rows={d.zones} keyOf={(z) => z.price} cols={[{ k: "kind", label: "Zone", f: (z) => <Badge tone={z.kind === "support" ? "up" : "down"}>{z.kind}</Badge> }, { k: "price", label: "Range", r: true, f: (z) => `${num(z.low, 1)}–${num(z.high, 1)}` }, { k: "touches", label: "Tests", r: true }, { k: "distance_pct", label: "Away", r: true, f: (z) => pct(z.distance_pct, 1) }]} empty="No clear zone" /></Card>
          <Card title="Fibonacci levels" sub={d.fibonacci && `Last 120 sessions, ${d.fibonacci.direction} swing`}>{d.fibonacci ? <Table label="Fibonacci" rows={Object.entries(d.fibonacci.levels).map(([k, v]) => ({ k, v }))} keyOf={(x) => x.k} cols={[{ k: "k", label: "Level" }, { k: "v", label: "Price", r: true, f: (x) => num(x.v) }]} /> : <p className="text-mute">{NA}</p>}</Card>
        </div></>; }}</Load>
    </Page>
  );
}
