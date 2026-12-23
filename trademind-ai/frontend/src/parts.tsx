import { Database, Upload } from "lucide-react";
import { Link } from "react-router-dom";
import { day, inr, NA, num, setUI, short, useApi, when, type Any } from "./api";
import { bars, calendar, Chart, donut, line, spec, specTable } from "./charts";
import { Badge, biasTone, Btn, Empty, PnL, Rich, Risk, Spark, Sym, type Col } from "./ui";

export const RANGES: [string, string][] = [["1M", "1M"], ["3M", "3M"], ["6M", "6M"], ["1Y", "1Y"], ["ALL", "All"]];
export const cut = (s: Any[], r: string) => { const n = { "1M": 22, "3M": 64, "6M": 126, "1Y": 251 }[r]; return n ? s.slice(-n) : s; };
export const rebase = (s: Any[], k: string) => { const b = s[0]?.[k]; return s.map((x) => (b ? +((x[k] / b - 1) * 100).toFixed(2) : 0)); };

export const NoPortfolio = () => (
  <Empty title="No portfolio data yet" action={<><Link to="/settings?tab=import"><Btn kind="pri"><Upload size={14} />Import tradebook or holdings</Btn></Link><Link to="/settings?tab=brokers"><Btn><Database size={14} />Connect broker</Btn></Link><Btn onClick={() => setUI({ space: "demo" })}>See demo</Btn></>}>
    Broker se tradebook CSV/Excel download karke yahan daalein. Tab tak koi number nahi dikhaya jayega, kyunki andaza lagana galat hoga.
  </Empty>
);
export const Warns = ({ w }: { w?: string[] }) => (w?.length ? <ul className="space-y-1 rounded-lg border border-warn/40 bg-warn/10 px-4 py-2.5 text-xs">{w.map((x) => <li key={x}>⚠ {x}</li>)}</ul> : null);
export const Fresh = ({ q }: { q: Any }) => (!q ? <Badge>No price</Badge> : <span className="text-[11px] text-mute" title={q.source}>{q.stale && <Badge tone="warn">Old price</Badge>} {q.kind === "live" ? "Live" : q.kind === "delayed" ? "Delayed" : "Close"} · {q.kind === "eod" ? day(q.as_of?.slice(0, 10)) : when(q.as_of)}</span>);

export const holdCols: Col[] = [
  { k: "symbol", label: "Stock", f: (h) => <Sym s={h.symbol} name={h.name} /> }, { k: "qty", label: "Qty", r: true, f: (h) => num(h.qty, h.qty % 1 ? 2 : 0) }, { k: "avg", label: "Avg cost", r: true, f: (h) => num(h.avg) }, { k: "price", label: "Price", r: true, f: (h) => <span title={h.source}>{num(h.price)}{h.stale && <> <Badge tone="warn">old</Badge></>}</span> },
  { k: "invested", label: "Invested", r: true, f: (h) => inr(h.invested, 0) }, { k: "value", label: "Value", r: true, f: (h) => inr(h.value, 0) }, { k: "pnl", label: "Unrealised", r: true, f: (h) => <PnL v={h.pnl} p={h.pnl_pct} /> }, { k: "day", label: "Day", r: true, f: (h) => <PnL v={h.day} p={h.day_pct} /> }, { k: "weight", label: "Weight", r: true, f: (h) => num(h.weight, 1) + "%" },
  { k: "risk_score", label: "Risk", f: (h) => <Risk r={h.risk} /> }, { k: "spark", label: "30 days", f: (h) => <Spark data={h.spark} />, sort: (h) => h.m1 },
];
const D = (s: Any[]) => s.map((x) => x.d);
export const Growth = ({ s, fill, h }: Any) => <Chart fill={fill} h={h} label="Portfolio value" make={line(D(s), [{ name: "Portfolio value", data: s.map((x: Any) => x.equity), area: true }], { zero: true })} table={{ cols: ["Date", "Value"], rows: s.slice(-250).reverse().map((x: Any) => [x.d, inr(x.equity)]) }} />;
export const Equity = ({ s, fill, h }: Any) => { let a = 0; const c = s.map((x: Any) => +(a += x.pnl).toFixed(2)); return <Chart fill={fill} h={h} label="Cumulative net profit and loss, deposits excluded" make={line(D(s), [{ name: "Cumulative net P&L", data: c, area: true }])} table={{ cols: ["Date", "Cumulative P&L"], rows: s.map((x: Any, i: number) => [x.d, inr(c[i])]).slice(-250).reverse() }} />; };
export const VsNifty = ({ s, fill, h }: Any) => { const a = rebase(s, "idx"), b = rebase(s, "nifty"); return <Chart fill={fill} h={h} label="Portfolio return compared with NIFTY 50" make={line(D(s), [{ name: "Portfolio (time-weighted)", data: a }, { name: "NIFTY 50", data: b }], { f: (v) => num(v) + "%", ax: (v) => num(v, 0) + "%" })} table={{ cols: ["Date", "Portfolio %", "NIFTY %"], rows: s.map((x: Any, i: number) => [x.d, num(a[i]), num(b[i])]).slice(-250).reverse() }} />; };
export const Daily = ({ s, fill, h }: Any) => <Chart fill={fill} h={h} label="Daily profit and loss" make={bars(D(s), [{ name: "Day P&L", data: s.map((x: Any) => x.pnl) }], { signed: true })} table={{ cols: ["Date", "P&L"], rows: s.slice(-250).reverse().map((x: Any) => [x.d, inr(x.pnl)]) }} />;
export const Monthly = ({ m, fill, h }: Any) => <Chart fill={fill} h={h} label="Monthly net profit and loss" make={bars(m.map((x: Any) => x.m), [{ name: "Net P&L", data: m.map((x: Any) => x.pnl) }], { signed: true })} table={{ cols: ["Month", "P&L", "Return %"], rows: [...m].reverse().map((x: Any) => [x.m, inr(x.pnl), num(x.ret)]) }} />;
export const Draw = ({ s, fill, h }: Any) => <Chart fill={fill} h={h} label="Drawdown from peak" make={line(D(s), [{ name: "Drawdown", data: s.map((x: Any) => x.dd), area: true, color: "#e76624" }], { f: (v) => num(v) + "%", ax: (v) => num(v, 0) + "%" })} table={{ cols: ["Date", "Drawdown %"], rows: s.slice(-250).reverse().map((x: Any) => [x.d, num(x.dd)]) }} />;
export const Flow = ({ m, mode, fill, h }: Any) => (mode === "cash" ? <Chart fill={fill} h={h} label="Deposits and withdrawals by month" make={bars(m.map((x: Any) => x.m), [{ name: "Deposits", data: m.map((x: Any) => x.dep) }, { name: "Withdrawals", data: m.map((x: Any) => -x.wd) }], { stack: true })} table={{ cols: ["Month", "Deposits", "Withdrawals"], rows: [...m].reverse().map((x: Any) => [x.m, inr(x.dep), inr(x.wd)]) }} />
  : <Empty title="Deposits not recorded">My Portfolio page par bank se kiye deposits/withdrawals add karein. Deposits ko kabhi profit nahi gina jata.</Empty>);
export const Donut = ({ items, label, centre, fill, h }: Any) => <Chart fill={fill} h={h} label={label} make={donut(items, centre)} table={{ cols: ["", "Value", "%"], rows: items.map((x: Any) => [x.name, inr(x.value, 0), num(x.pct ?? 0, 1)]) }} />;
export const RiskBars = ({ items, fill, h }: Any) => <Chart fill={fill} h={h} label="Portfolio value by risk category" make={bars(items.map((x: Any) => x.name), [{ name: "Value", data: items.map((x: Any) => x.value) }], { horiz: true, labels: true, f: short })} table={{ cols: ["Risk", "Value", "%"], rows: items.map((x: Any) => [x.name, inr(x.value, 0), num(x.pct, 1)]) }} />;
export const WinLoss = ({ st, trips, fill, h }: Any) => {
  if (!st.count) return <Empty title="No closed trades yet" />;
  const e = [-5000, -2000, -500, 0, 500, 2000, 5000], n = ["< −5K", "−5K to −2K", "−2K to −500", "−500 to 0", "0 to 500", "500 to 2K", "2K to 5K", "> 5K"], c = n.map(() => 0);
  trips.forEach((t: Any) => c[e.findIndex((x) => t.net < x) === -1 ? 7 : e.findIndex((x) => t.net < x)]++);
  return <Chart fill={fill} h={h} label="Number of closed trades by net result" make={(t) => { const o = bars(n, [{ name: "Trades", data: c }], { f: (v) => num(v, 0) })(t); o.series[0].data.forEach((x: Any, i: number) => { x.itemStyle.color = i < 4 ? t.down : t.up; }); return o; }} table={{ cols: ["Net result (₹)", "Trades"], rows: n.map((x, i) => [x, c[i]]) }} />;
};
export const Cal = ({ s, year, fill, h }: Any) => <Chart fill={fill} h={h} label={`Daily P&L calendar ${year}`} make={calendar(s.filter((x: Any) => x.d.startsWith(year)).map((x: Any) => [x.d, x.pnl]), year)} table={{ cols: ["Date", "P&L"], rows: s.filter((x: Any) => x.d.startsWith(year)).reverse().map((x: Any) => [x.d, inr(x.pnl)]) }} />;

/** One answer of the assistant: text, numbers, chart and where they came from. */
export function Answer({ a }: { a: Any }) {
  return (
    <div className="space-y-3">
      <div className="space-y-1.5 text-[13.5px] leading-relaxed">{a.lines.map((l: string, i: number) => <p key={i}><Rich t={l} /></p>)}</div>
      {a.facts.length > 0 && <div className="flex flex-wrap gap-2">{a.facts.map((f: Any) => <span key={f.label} className="rounded-lg border border-line px-2.5 py-1 text-xs"><span className="text-mute">{f.label}</span> <b className="num">{f.value}</b></span>)}</div>}
      {a.chart && <div className="rounded-lg border border-line p-3"><p className="mb-1 text-xs font-medium text-mute">{a.chart.title}</p><Chart h={210} label={a.chart.title} make={spec(a.chart)} table={specTable(a.chart)} /></div>}
      {a.llm_note && <p className="text-xs text-warn">{a.llm_note}</p>}
      <p className="text-[11px] text-mute">{a.by}{a.sources.length > 0 && <> · Source: {a.sources.join("; ")}</>}{a.symbol && <> · <Link className="underline" to={`/stock/${a.symbol}`}>Open {a.symbol}</Link></>}</p>
    </div>
  );
}
export function NewsRow({ n, now }: { n: Any; now?: string }) {
  const an = n.analysis || {}, hrs = now ? (+new Date(now) - +new Date(n.published_at)) / 36e5 : null;
  return (
    <article className="border-b border-line/60 py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-mute">
        <Badge tone={an.status === "rumour" ? "down" : n.official ? "pri" : "mute"}>{an.status === "rumour" ? "Unconfirmed report" : n.official ? "Official" : an.status === "opinion" ? "Opinion" : "Press"}</Badge>
        <span>{n.source}</span>·<time>{when(n.published_at)}</time>{hrs !== null && hrs < 3 && <Badge tone="up">New</Badge>}{hrs !== null && hrs > 72 && <Badge>Old news</Badge>}
        {n.symbol && <Link to={`/stock/${n.symbol}`} className="font-semibold text-pri-ink">{n.symbol}</Link>}{n.industry && <span>{n.industry}</span>}
        {n.sentiment !== "neutral" && <Badge tone={biasTone(n.sentiment)}>Possible {n.sentiment}</Badge>}{n.importance >= 3 && <Badge tone="warn">Important</Badge>}
      </div>
      <h3 className="mt-1 text-[13.5px] leading-snug font-medium">{/^https?:/.test(n.link || "") ? <a href={n.link} target="_blank" rel="noopener noreferrer" className="hover:text-pri-ink">{n.headline}</a> : n.headline}</h3>
      {n.importance >= 2 && an.positive && <details className="mt-1.5 text-[12.5px]"><summary className="text-pri-ink">Why it may matter</summary>
        <dl className="mt-2 grid gap-2 sm:grid-cols-2">{[["Possible upside", an.positive], ["Possible downside", an.downside], ["Next few days", an.short_term], ["Long term", an.long_term], ["Size", an.amount_cr ? `₹${num(an.amount_cr)} Cr${an.size_pct ? ` (${num(an.size_pct)}% of market cap)` : ""}` : null], ["Uncertainty", an.uncertainty], ["Reasoning", an.reasoning]].filter((x) => x[1]).map(([a, b]) => <div key={a} className="rounded-lg bg-raise/60 px-3 py-2"><dt className="text-[11px] text-mute">{a}</dt><dd>{b}</dd></div>)}</dl>
        {an.check?.length > 0 && <p className="mt-2 text-mute">Verify: {an.check.join(" ")} <b className="text-warn">{an.view}</b></p>}</details>}
    </article>
  );
}
export function MarketMini() {
  const q = useApi("/market/overview");
  const l = q.data?.indices?.slice(0, 5) || [];
  return l.length ? <ul className="divide-y divide-line/60">{l.map((i: Any) => <li key={i.name} className="flex items-center justify-between gap-2 py-2 text-[13px]"><span className="min-w-0 truncate">{i.name}</span><Spark data={i.spark} w={70} /><span className="num text-right">{num(i.close)}<br /><PnLpct v={i.day} /></span></li>)}</ul> : <p className="py-6 text-center text-mute">{q.isLoading ? "Loading…" : NA}</p>;
}
export const PnLpct = ({ v }: { v: Any }) => <span className={`num text-xs font-medium whitespace-nowrap ${v == null ? "text-mute" : v > 0 ? "text-up" : v < 0 ? "text-down" : "text-mute"}`}>{v == null ? NA : `${v > 0 ? "▲ +" : v < 0 ? "▼ −" : ""}${num(Math.abs(v))}%`}</span>;
