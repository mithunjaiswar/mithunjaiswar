import { Download, Pencil, Plus, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { day, download, inr, num, pct, short, today, useApi, when, type Any } from "../api";
import { bars, Chart } from "../charts";
import { Cal, cut, Daily, Donut, Draw, Equity, Flow, Growth, holdCols, Monthly, NoPortfolio, RANGES, VsNifty, Warns } from "../parts";
import { Badge, Btn, Card, Del, Empty, Grid, Load, Note, Page, PnL, RecordForm, Sel, Sym, Table, Tabs, Tile, type F } from "../ui";
import { FoSection, UsStocks } from "./extra";

export const TRADE_F: F[] = [{ k: "symbol", label: "Stock", type: "symbol" }, { k: "side", label: "Side", type: "select", options: ["BUY", "SELL"] }, { k: "qty", label: "Quantity", type: "number" }, { k: "price", label: "Price per share ₹", type: "number" }, { k: "date", label: "Date", type: "date" }, { k: "time", label: "Time", type: "time", opt: true }, { k: "exchange", label: "Exchange", type: "select", options: ["NSE", "BSE"] }, { k: "charges", label: "Total charges ₹", type: "number", opt: true, hint: "Leave empty to calculate from Settings" }, { k: "strategy", label: "Strategy tag", opt: true }];
const FLOW_F: F[] = [{ k: "date", label: "Date", type: "date" }, { k: "kind", label: "Type", type: "select", options: [["deposit", "Deposit to broker"], ["withdrawal", "Withdrawal to bank"], ["dividend", "Dividend received"], ["charge", "Other charge (AMC, DP)"]] }, { k: "amount", label: "Amount ₹", type: "number" }, { k: "note", label: "Note", opt: true }];

export function Portfolio() {
  const q = useApi("/portfolio"), [r, setR] = useState("1Y"), [f, setF] = useState<Any>(null), [p, setP] = useState(1);
  const tr = useApi(`/trades?page=${p - 1}`), cf = useApi("/cashflows");
  return (
    <Page title="My Portfolio" sub="Built from your trades with FIFO matching. Deposits are money added, never profit." actions={<><Btn onClick={() => setF(["trade", { side: "BUY", exchange: "NSE", date: today() }])}><Plus size={14} />Add trade</Btn><Btn onClick={() => setF(["flow", { kind: "deposit", date: today() }])}><Plus size={14} />Deposit / withdrawal</Btn><Link to="/settings?tab=import"><Btn kind="pri"><Upload size={14} />Import</Btn></Link></>}>
      <Load q={q} h={420}>{(d) => d.source === "none" ? <Card><NoPortfolio /></Card> : <>
        <Warns w={d.warnings} />
        <Grid cols="grid-cols-2 xl:grid-cols-6"><Tile label="Current value" value={inr(d.totals.current, 0)} /><Tile label="Invested" value={inr(d.totals.invested, 0)} /><Tile label="Net after charges" value={inr(d.totals.net, 0)} delta={d.totals.total_return} /><Tile label="Cash with broker" value={inr(d.totals.cash, 0)} /><Tile label="Net deposits" value={inr(d.totals.deposits == null ? null : d.totals.deposits - (d.totals.withdrawals || 0), 0)} /><Tile label="XIRR" value={pct(d.totals.xirr)} /></Grid>
        <div className="flex justify-end"><Tabs label="Date range" tabs={RANGES} value={r} onChange={setR} /></div>
        <div className="grid gap-4 xl:grid-cols-2"><Card title="Portfolio value"><Growth s={cut(d.series, r)} /></Card><Card title="Return vs NIFTY 50" sub="Dividends excluded on both sides"><VsNifty s={cut(d.series, r)} /></Card><Card title="Sector allocation"><Donut items={d.sectors} label="Sector allocation" centre={short(d.totals.current)} /></Card><Card title="Cash flow"><Flow m={d.monthly} mode={d.mode} h={260} /></Card></div>
      </>}</Load>
      <Card title={`Trades (${num(tr.data?.total ?? 0, 0)})`} right={<Btn onClick={() => download("/export/trades.csv", "trades.csv")}><Download size={14} />CSV</Btn>}><Load q={tr}>{(d) => <><Table label="Trades" rows={d.rows} max={100} empty="No trades yet" cols={[{ k: "date", label: "Date", f: (t) => <>{day(t.date)}{t.time && <span className="block text-[11px] text-mute">{t.time.slice(0, 5)}</span>}</>, sort: (t) => t.date + (t.time || "") }, { k: "symbol", label: "Stock", f: (t) => <Sym s={t.symbol} /> }, { k: "side", label: "Side", f: (t) => <Badge tone={t.side === "BUY" ? "pri" : "warn"}>{t.side}</Badge> }, { k: "qty", label: "Qty", r: true, f: (t) => num(t.qty, t.qty % 1 ? 2 : 0) }, { k: "price", label: "Price", r: true, f: (t) => num(t.price) }, { k: "v", label: "Value", r: true, f: (t) => inr(t.qty * t.price, 0), sort: (t) => t.qty * t.price }, { k: "charges", label: "Charges", r: true, f: (t) => (t.charges == null ? "calculated" : num(t.charges)) }, { k: "strategy", label: "Strategy", f: (t) => t.strategy || "—" }, { k: "source", label: "Source" }, { k: "a", label: "", f: (t) => <span className="flex justify-end"><Btn kind="bare" aria-label="Edit trade" className="!px-2" onClick={() => setF(["trade", { ...t, time: t.time?.slice(0, 5) }])}><Pencil size={14} /></Btn><Del path={`/trades/${t.id}`} what={`${t.side} ${t.symbol} ${t.date}`} /></span> }]} />
        {d.total > 100 && <div className="mt-3 flex items-center justify-center gap-3 text-xs"><Btn disabled={p < 2} onClick={() => setP(p - 1)}>Newer</Btn>Page {p} of {Math.ceil(d.total / 100)}<Btn disabled={p * 100 >= d.total} onClick={() => setP(p + 1)}>Older</Btn></div>}</>}</Load></Card>
      <Card title="Deposits, withdrawals and other entries"><Load q={cf}>{(l) => <Table label="Cash flows" rows={l} empty="None recorded. Without them the app cannot know your cash balance or XIRR on deposits." cols={[{ k: "date", label: "Date", f: (x) => day(x.date) }, { k: "kind", label: "Type", f: (x) => <span className="capitalize">{x.kind}</span> }, { k: "amount", label: "Amount", r: true, f: (x) => inr(x.amount) }, { k: "note", label: "Note" }, { k: "a", label: "", f: (x) => <span className="flex justify-end"><Btn kind="bare" aria-label="Edit entry" className="!px-2" onClick={() => setF(["flow", x])}><Pencil size={14} /></Btn><Del path={`/cashflows/${x.id}`} what={`${x.kind} ${x.date}`} /></span> }]} />}</Load></Card>
      {f && <RecordForm path={f[0] === "trade" ? "/trades" : "/cashflows"} title={(f[1].id ? "Edit " : "Add ") + (f[0] === "trade" ? "trade" : "entry")} init={f[1]} fields={f[0] === "trade" ? TRADE_F : FLOW_F} map={(v) => ("note" in v ? { ...v, note: v.note || "" } : v)} onClose={() => setF(null)} />}
    </Page>
  );
}

export function Holdings() {
  const q = useApi("/portfolio"), [sec, setSec] = useState(""), [open, setOpen] = useState<Any>(null);
  return (
    <Page title="Holdings" sub={q.data?.as_of ? `Prices as of ${when(q.data.as_of)}` : undefined} actions={<Btn onClick={() => download("/export/holdings.csv", "holdings.csv")}><Download size={14} />CSV</Btn>}>
      <Load q={q} h={420}>{(d) => { if (!d.holdings.length) return <Card>{d.source === "none" ? <NoPortfolio /> : <Empty title="No open holdings" />}</Card>; const l = d.holdings.filter((h: Any) => !sec || h.sector === sec) ; return <>
        <Warns w={d.warnings} />
        <Grid cols="grid-cols-2 xl:grid-cols-5"><Tile label="Stocks held" value={d.holdings.length} /><Tile label="Invested" value={inr(d.totals.invested, 0)} /><Tile label="Current value" value={inr(d.totals.current, 0)} /><Tile label="Unrealised P&L" value={inr(d.totals.unrealised, 0)} delta={d.totals.unrealised_pct} /><Tile label="Latest session" value={inr(d.totals.day, 0)} delta={d.totals.day_pct} /></Grid>
        <Card title="All holdings" right={<div className="w-56"><Sel label="Sector" value={sec} onChange={setSec} options={[["", "All sectors"], ...[...new Set<string>(d.holdings.map((h: Any) => h.sector).filter(Boolean))].sort().map((x) => [x, x])]} /></div>}><Table label="Holdings" rows={l} init={["value", -1]} cols={holdCols} keyOf={(h) => h.symbol} onRow={setOpen} /><p className="mt-2 text-xs text-mute">Click a row to see its purchase lots.</p></Card>
        {open && <Card title={`${open.symbol}: purchase lots`} right={<Btn onClick={() => setOpen(null)}>Close</Btn>}>{open.lots?.length ? <Table label="Lots" rows={open.lots} keyOf={(_, i) => i} cols={[{ k: "date", label: "Bought", f: (x) => day(x.date) }, { k: "qty", label: "Qty left", r: true, f: (x) => num(x.qty, x.qty % 1 ? 2 : 0) }, { k: "price", label: "Cost", r: true, f: (x) => num(x.price) }, { k: "p", label: "Unrealised", r: true, f: (x) => <PnL v={open.price == null ? null : (open.price - x.price) * x.qty} />, sort: (x) => x.price }, { k: "t", label: "Held", f: (x) => { const n = Math.floor((Date.now() - +new Date(x.date)) / 864e5); return `${n} days · ${n > 365 ? "long term" : "short term"}`; } }]} /> : <p className="text-[13px] text-mute">Holdings file se aaya hai, isliye alag-alag khareed ki tareekh pata nahi. Tradebook import karne par lots dikhenge.</p>}</Card>}
      </>; }}</Load>
    </Page>
  );
}

export function Positions() {
  const q = useApi("/positions", { every: 60_000 });
  return (
    <Page title="Open Positions" sub="Read-only. Positions can be watched here but never opened or closed at the broker.">
      <Load q={q} h={300}>{(d) => { const bp = d.broker.flatMap((b: Any) => b.positions.map((x: Any) => ({ ...x, broker: b.broker }))); return <>
        {d.broker.length > 0 && <Grid cols="grid-cols-2 md:grid-cols-4">{d.broker.map((b: Any) => <Tile key={b.broker} label={`${b.broker}: available funds`} value={typeof b.funds === "object" ? inr(b.funds?.available ?? b.funds?.cash) : inr(b.funds)} delta={null} deltaText={`synced ${when(b.at)}`} />)}</Grid>}
        <Card title="Broker positions">{bp.length ? <Table label="Broker positions" rows={bp} keyOf={(_, i) => i} cols={[{ k: "symbol", label: "Instrument", f: (x) => <b>{x.symbol}</b> }, { k: "broker", label: "Broker" }, { k: "product", label: "Product" }, { k: "qty", label: "Qty", r: true }, { k: "avg", label: "Avg", r: true, f: (x) => num(x.avg) }, { k: "ltp", label: "Last", r: true, f: (x) => num(x.ltp) }, { k: "pnl", label: "P&L", r: true, f: (x) => <PnL v={x.pnl} /> }]} /> : <Empty title="No broker positions" action={<Link to="/settings?tab=brokers"><Btn>Connect broker</Btn></Link>}>Intraday aur F&O positions broker sync se aate hain. CSV mein ye nahi hote.</Empty>}</Card>
        <FoSection view="open" />{d.broker.map((b: Any) => <UsStocks key={b.broker} b={b} />)}
        <Card title="Your trades today">{d.today.length ? <Table label="Today" rows={d.today} keyOf={(_, i) => i} cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} /> }, { k: "side", label: "Side" }, { k: "qty", label: "Qty", r: true }, { k: "price", label: "Price", r: true, f: (x) => num(x.price) }]} /> : <p className="text-[13px] text-mute">No trades recorded today.</p>}</Card>
        <Card title="Paper trading positions" sub="Virtual money" right={<Link to="/paper"><Btn>Open Paper Trading</Btn></Link>}><Table label="Paper positions" rows={d.paper} keyOf={(x) => x.account_id + x.symbol} empty="No paper positions" cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} /> }, { k: "account", label: "Account" }, { k: "qty", label: "Qty", r: true }, { k: "avg", label: "Avg", r: true, f: (x) => num(x.avg) }, { k: "ltp", label: "Price", r: true, f: (x) => num(x.ltp) }, { k: "stop", label: "Stop", r: true, f: (x) => num(x.stop) }, { k: "pnl", label: "P&L", r: true, f: (x) => <PnL v={x.pnl} /> }]} /></Card>
      </>; }}</Load>
    </Page>
  );
}

export function Pnl() {
  const q = useApi("/portfolio"), [r, setR] = useState("1Y"), [fy, setFy] = useState(""), [yr, setYr] = useState(today().slice(0, 4));
  return (
    <Page title="Profit and Loss" sub="Realised by FIFO, with every charge separated." actions={<><Tabs label="Date range" tabs={RANGES} value={r} onChange={setR} /><Btn onClick={() => download("/export/pnl.csv", "realised-pnl.csv")}><Download size={14} />CSV</Btn></>}>
      <Load q={q} h={420}>{(d) => { if (d.source === "none") return <><Card><NoPortfolio /></Card><FoSection view="closed" /></>; const t = d.totals, s = cut(d.series, r), st = d.stats, FY = (x: string) => { const [y, m] = x.split("-").map(Number); return m > 3 ? `FY${String(y + 1).slice(2)}` : `FY${String(y).slice(2)}`; }; const fys = [...new Set<string>(d.trips.map((x: Any) => FY(x.sell_date)))].sort().reverse(), trips = d.trips.filter((x: Any) => !fy || FY(x.sell_date) === fy), sum = (k: string, f = (_: Any) => true) => trips.filter(f).reduce((a: number, x: Any) => a + x[k], 0), lt = (x: Any) => x.kind !== "intraday" && x.days > 365; const years = [...new Set<string>(d.series.map((x: Any) => x.d.slice(0, 4)))]; return <>
        <Warns w={d.warnings} />
        <Grid cols="grid-cols-2 md:grid-cols-4">{[["Realised (gross)", t.realised], ["Unrealised", t.unrealised], ["Dividends (estimated)", t.dividends], ["Brokerage", t.brokerage == null ? null : -t.brokerage], ["Taxes and other charges", t.taxes == null ? null : -t.taxes], ["Net after charges", t.net], ["Today", t.day], ["This month", t.month]].map(([l, v]) => <Tile key={l as string} label={l} value={<PnL v={v} />} />)}</Grid>
        <div className="grid gap-4 xl:grid-cols-2"><Card title="Cumulative net P&L"><Equity s={s} /></Card><Card title="Drawdown"><Draw s={s} /></Card><Card title="Daily P&L"><Daily s={s} /></Card><Card title="Monthly P&L"><Monthly m={d.monthly.slice(-24)} /></Card></div>
        <Card title="P&L calendar" right={<Tabs label="Year" value={yr} onChange={setYr} tabs={years.slice(-5).map((y) => [y, y])} />}><Cal s={d.series} year={yr} h={210} /></Card>
        <Card title="Closed trades" sub={`${trips.length} trades · win rate ${st.win_rate == null ? "—" : num(st.win_rate, 1) + "%"} · average profit ${inr(st.avg_profit, 0)} · average loss ${inr(st.avg_loss, 0)} · profit factor ${num(st.profit_factor)}`} right={<div className="w-36"><Sel label="Financial year" value={fy} onChange={setFy} options={[["", "All"], ...fys.map((x) => [x, x])]} /></div>}>
          <Grid cols="grid-cols-2 xl:grid-cols-4" className="mb-4">{[["Intraday (gross)", sum("gross", (x) => x.kind === "intraday")], ["Short term ≤ 12 months", sum("gross", (x) => x.kind !== "intraday" && !lt(x))], ["Long term > 12 months", sum("gross", lt)], ["Net of charges", sum("net")]].map(([l, v]) => <Tile key={l as string} label={l} value={<PnL v={v} />} />)}</Grid>
          <Table label="Closed trades" rows={trips} keyOf={(_, i) => i} init={["sell_date", -1]} cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} /> }, { k: "kind", label: "Type" }, { k: "qty", label: "Qty", r: true, f: (x) => num(x.qty, x.qty % 1 ? 2 : 0) }, { k: "buy_date", label: "Bought", f: (x) => day(x.buy_date) }, { k: "buy", label: "Buy", r: true, f: (x) => num(x.buy) }, { k: "sell_date", label: "Sold", f: (x) => day(x.sell_date) }, { k: "sell", label: "Sell", r: true, f: (x) => num(x.sell) }, { k: "gross", label: "Gross", r: true, f: (x) => <PnL v={x.gross} /> }, { k: "charges", label: "Charges", r: true, f: (x) => num(x.charges) }, { k: "net", label: "Net", r: true, f: (x) => <PnL v={x.net} p={x.ret_pct} /> }, { k: "days", label: "Days", r: true }]} />
          <Note>Short/long term split sirf samajhne ke liye hai. Tax filing se pehle broker ke tax P&L aur CA se milaan karein.</Note></Card>
        <Card title="P&L by stock"><ByStock t={trips} /></Card>
        <FoSection view="closed" />
      </>; }}</Load>
    </Page>
  );
}
function ByStock({ t }: { t: Any[] }) {
  const m: Record<string, number> = {};
  t.forEach((x) => (m[x.symbol] = (m[x.symbol] || 0) + x.net));
  const l = Object.entries(m).sort((a, b) => b[1] - a[1]);
  return l.length ? <Chart h={Math.max(180, l.length * 26)} label="Realised net P&L by stock" make={bars(l.map((x) => x[0]), [{ name: "Net", data: l.map((x) => +x[1].toFixed(2)) }], { signed: true, horiz: true, labels: true })} table={{ cols: ["Stock", "Net"], rows: l.map((x) => [x[0], inr(x[1])]) }} /> : <Empty title="No closed trades" />;
}
