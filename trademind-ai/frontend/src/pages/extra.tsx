import { Bell, ExternalLink, Plus, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, day, inr, num, today, useAct, useApi, when, type Any } from "../api";
import { Badge, Btn, Card, Del, Empty, Err, Fold, Grid, Inp, Load, Modal, Note, Num, PnL, Sel, Sym, Table, Tile, useToast } from "../ui";

/** Futures and options: kept apart from the equity portfolio on purpose. */
export function FoSection({ view }: { view: "open" | "closed" }) {
  const q = useApi("/fo", { every: 120_000 }), [add, setAdd] = useState(false), [all, setAll] = useState(false);
  return <Load q={q} h={160}>{(d) => { const o = view === "open", rows = d[view]; if (!o && !d.trades) return null; return <>
    <Card title={o ? "Futures and options: open" : "Futures and options: closed"} sub={o ? "Tracked from your tradebook, contract notes and broker sync. End-of-day prices from the exchange." : `${d.totals.count} closed · win rate ${d.totals.win_rate == null ? "—" : num(d.totals.win_rate, 1) + "%"} · not added to the equity figures above`} right={o && <span className="flex gap-2">{d.trades > 0 && <Btn onClick={() => setAll(true)}>All F&O trades</Btn>}<Btn onClick={() => setAdd(true)}><Plus size={14} />Add F&O trade</Btn></span>}>
      {d.trades > 0 && <Grid cols="grid-cols-2 md:grid-cols-4" className="mb-3">{(o ? [["Open contracts", d.open.length], ["Unrealised (last close)", <PnL key="m" v={d.open.length ? d.totals.mtm : null} />], ["Contract value", inr(d.totals.exposure, 0)], ["In ban period", d.open.filter((x: Any) => x.banned).length]] : [["Gross P&L", <PnL key="g" v={d.totals.realised} />], ["Charges", inr(d.totals.charges)], ["Net P&L", <PnL key="n" v={d.totals.net} />], ["This FY net", <PnL key="y" v={d.by_year.at(-1)?.net} />]]).map(([l, v]) => <Tile key={l as string} label={l} value={v} />)}</Grid>}
      {d.warnings.map((w: string) => <Note key={w} tone="warn">{w}</Note>)}
      {o ? <Table label="Open F&O" rows={rows} keyOf={(x) => x.contract} empty="No open futures or options" cols={[{ k: "contract", label: "Contract", f: (x) => <><b className="font-medium">{x.contract}</b>{x.banned && <Badge tone="down">F&O ban</Badge>}<span className="block text-[11px] text-mute">expires {day(x.expiry)} · {x.days_left} days</span></> }, { k: "qty", label: "Qty", r: true, f: (x) => <>{num(x.qty, 0)}{x.lots != null && <span className="block text-[11px] text-mute">{num(x.lots, x.lots % 1 ? 2 : 0)} lots</span>}</> }, { k: "avg", label: "Avg", r: true, f: (x) => num(x.avg) }, { k: "price", label: "Last close", r: true, f: (x) => <>{num(x.price)}{x.price_date && <span className="block text-[11px] text-mute">{day(x.price_date)}</span>}</> }, { k: "spot", label: "Underlying", r: true, f: (x) => num(x.spot) }, { k: "pnl", label: "P&L", r: true, f: (x) => <PnL v={x.pnl} /> }, { k: "max_loss", label: "Most you can lose", r: true, f: (x) => (x.max_loss == null ? "Not limited" : inr(x.max_loss, 0)) }, { k: "risk", label: "Note", f: (x) => <span className="block min-w-48 text-xs text-mute">{x.risk}</span> }]} />
        : <Table label="Closed F&O" rows={rows} keyOf={(_, i) => i} max={25} empty="No closed futures or options" cols={[{ k: "contract", label: "Contract", f: (x) => <b className="font-medium">{x.contract}</b> }, { k: "direction", label: "Side" }, { k: "qty", label: "Qty", r: true, f: (x) => num(x.qty, 0) }, { k: "open_date", label: "Opened", f: (x) => day(x.open_date) }, { k: "open", label: "Open at", r: true, f: (x) => num(x.open) }, { k: "close_date", label: "Closed", f: (x) => day(x.close_date) }, { k: "close", label: "Close at", r: true, f: (x) => num(x.close) }, { k: "how", label: "How", f: (x) => (x.how === "expiry" ? <Badge>expiry</Badge> : "trade") }, { k: "charges", label: "Charges", r: true, f: (x) => num(x.charges) }, { k: "net", label: "Net", r: true, f: (x) => <PnL v={x.net} /> }]} />}
      <div className="mt-2 text-xs text-mute">{d.note}{o && d.ban?.symbols?.length > 0 && <> Exchange ban list ({day(d.ban.date)}): {d.ban.symbols.join(", ")}.</>}</div>
    </Card>
    {add && <AddFo onClose={() => setAdd(false)} />}{all && <FoTrades onClose={() => setAll(false)} />}
  </>; }}</Load>;
}
function AddFo({ onClose }: { onClose: () => void }) {
  const [v, setV] = useState<Any>({ contract: "", exchange: "NSE", side: "BUY", qty: "", price: "", date: today() }), toast = useToast(), s = (k: string) => (x: string) => setV({ ...v, [k]: x });
  const m = useAct(() => api("/fo/trades", { body: v }), (r) => { toast(`${r.contract} added`); onClose(); });
  return <Modal title="Add F&O trade" onClose={onClose}><form className="space-y-3" onSubmit={(e) => { e.preventDefault(); m.mutate(0); }}>
    <Inp label="Contract" required value={v.contract} onChange={s("contract")} placeholder="NIFTY27JAN25000CE" hint="Broker jaisa naam. Exchange ki us din ki list se check hota hai." />
    <div className="grid grid-cols-2 gap-3"><Sel label="Side" value={v.side} onChange={s("side")} options={["BUY", "SELL"].map((x) => [x, x])} /><Sel label="Exchange" value={v.exchange} onChange={s("exchange")} options={["NSE", "BSE"].map((x) => [x, x])} /><Num label="Quantity (not lots)" required min={1} step={1} value={v.qty} onChange={s("qty")} /><Num label="Price ₹" required min={0.05} value={v.price} onChange={s("price")} /></div>
    <Inp label="Date" type="date" required max={today()} value={v.date} onChange={s("date")} /><Err e={m.error} /><Btn kind="pri" type="submit" busy={m.isPending}>Save</Btn></form></Modal>;
}
function FoTrades({ onClose }: { onClose: () => void }) {
  const [p, setP] = useState(0), q = useApi(`/fo/trades?page=${p}`);
  return <Modal wide title="F&O trades" onClose={onClose}><Load q={q}>{(d) => <><Table label="F&O trades" rows={d.rows} max={100} empty="No F&O trades" cols={[{ k: "date", label: "Date", f: (x) => day(x.date) }, { k: "contract", label: "Contract", f: (x) => <b className="font-medium">{x.contract}</b> }, { k: "side", label: "Side" }, { k: "qty", label: "Qty", r: true, f: (x) => num(x.qty, 0) }, { k: "price", label: "Price", r: true, f: (x) => num(x.price) }, { k: "source", label: "From" }, { k: "x", label: "", f: (x) => <Del path={`/fo/trades/${x.id}`} what={x.contract} /> }]} />
    {d.total > 100 && <div className="mt-3 flex items-center gap-2 text-xs"><Btn disabled={!p} onClick={() => setP(p - 1)}>Previous</Btn>{p * 100 + 1} to {Math.min(d.total, p * 100 + 100)} of {d.total}<Btn disabled={(p + 1) * 100 >= d.total} onClick={() => setP(p + 1)}>Next</Btn></div>}</>}</Load></Modal>;
}

export function UsStocks({ b }: { b: Any }) {
  const u = b.us; if (!u) return null;
  const usd = (x: Any) => (x == null ? "—" : `$${num(x)}`);
  return <Card title="US stocks at INDmoney" sub={`Cash ${usd(u.cash_usd)} · synced ${when(b.at)}`}><Table label="US stocks" rows={u.holdings} keyOf={(x) => x.symbol} empty="No US holdings" cols={[{ k: "symbol", label: "Stock", f: (x) => <b>{x.symbol}</b> }, { k: "qty", label: "Qty", r: true, f: (x) => String(+x.qty) }, { k: "avg_usd", label: "Avg cost", r: true, f: (x) => usd(x.avg_usd) }, { k: "invested_usd", label: "Invested", r: true, f: (x) => usd(x.invested_usd) }]} /><p className="mt-2 text-xs text-mute">Dollar mein. INDmoney is list ke saath current price nahi deta, isliye value ya rupee P&L nahi dikhaya aur net worth mein joda nahi gaya.{u.partial && " Sirf pehli 50 holdings aayi hain."}</p></Card>;
}

export function IpoDocs() {
  const q = useApi("/ipo/documents"), [t, setT] = useState("");
  return <Card title="New issue documents" sub="Filed with NSE and SEBI" right={<div className="w-56"><Inp label="Company" value={t} onChange={setT} placeholder="Filter" /></div>}><Load q={q} h={200}>{(d) => d.rows.length ? <><Table label="IPO documents" max={20} init={["date", -1]} keyOf={(x) => x.link} rows={d.rows.filter((x: Any) => x.company.toLowerCase().includes(t.toLowerCase()))} empty="No match" cols={[{ k: "date", label: "Filed", f: (x) => day(x.date) }, { k: "company", label: "Company", f: (x) => <><b className="font-medium">{x.company}</b> {x.listed && <Badge>listed</Badge>}</> }, { k: "doc", label: "Document" }, { k: "source", label: "Source" }, { k: "link", label: "", f: (x) => <a className="inline-flex items-center gap-1 underline" href={x.link} target="_blank" rel="noopener noreferrer">Open<ExternalLink size={12} /></a> }]} /><p className="mt-2 text-xs text-mute">{d.note} Updated {when(d.at)}.</p></> : <Empty title="No documents downloaded yet">Ye list roz subah, dopahar aur raat apne aap aati hai.</Empty>}</Load></Card>;
}

export function LatestResults() {
  const q = useApi("/results/latest");
  return <Card title="Latest quarterly results" sub="Read from the companies' own NSE filings"><Load q={q}>{(d) => <><Table label="Quarterly results" rows={d.rows} max={15} keyOf={(x) => x.symbol + x.period_end} empty="No filings read yet" cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} /> }, { k: "period_end", label: "Quarter ended", f: (x) => day(x.period_end) }, { k: "revenue", label: "Revenue ₹ Cr", r: true, f: (x) => num(x.revenue == null ? null : x.revenue / 1e7) }, { k: "net_income", label: "Net profit ₹ Cr", r: true, f: (x) => num(x.net_income == null ? null : x.net_income / 1e7) }, { k: "eps", label: "EPS ₹", r: true, f: (x) => num(x.eps) }, { k: "source", label: "Basis", f: (x) => (x.source.includes("consolidated") ? "Consolidated" : "Standalone") }]} /><p className="mt-2 text-xs text-mute">{d.companies} companies so far. {d.note}</p></>}</Load></Card>;
}

export function Overlap({ mine }: { mine: Any[] }) {
  const q = useApi("/mf/overlap"), [file, setFile] = useState<File | null>(null), [sheets, setSheets] = useState<Any[]>([]), [sh, setSh] = useState(""), [code, setCode] = useState(""), ref = useRef<HTMLInputElement>(null), toast = useToast();
  const m = useAct(async (sheet: string) => { const f = new FormData(); f.append("file", file!); f.append("sheet", sheet); f.append("code", code); return api("/mf/portfolio", { form: f }); }, (r) => { if (r.sheets) { setSheets(r.sheets); setSh(r.sheets[0].sheet); } else { toast(`${r.fund}: ${r.holdings} holdings saved`); setCode(""); } });
  return <Card title="Portfolio overlap" sub="Do two of your funds own the same shares?">
    <p className="mb-3 text-[13px] text-mute">Fund ke AMC ki website se "Monthly portfolio" ki Excel (.xlsx) download karein aur yahan daalein. Har AMC ye file har mahine free mein deta hai.</p>
    <div className="flex flex-wrap items-end gap-2"><input ref={ref} type="file" aria-label="Fund portfolio file" accept=".xlsx" className="field !w-auto max-w-full" onChange={(e) => { setFile(e.target.files?.[0] || null); setSheets([]); m.reset(); }} />{!sheets.length && <Btn disabled={!file} busy={m.isPending} onClick={() => m.mutate("")}><Upload size={14} />Read file</Btn>}</div>
    {sheets.length > 0 && <div className="mt-3 grid items-end gap-2 md:grid-cols-[1fr_1fr_auto]"><Sel label="Fund in this file" value={sh} onChange={setSh} options={sheets.map((x) => [x.sheet, `${x.fund} (${x.holdings})`])} /><Sel label="Is this one of your funds?" value={code} onChange={setCode} options={[["", "No, only compare"], ...mine.map((x) => [x.code, x.name])]} /><Btn kind="pri" busy={m.isPending} onClick={() => m.mutate(sh)}>Save fund</Btn></div>}
    <div className="mt-3"><Err e={m.error} /></div>
    <Load q={q} h={80}>{(d) => d.funds.length ? <div className="space-y-3"><Table label="Fund portfolios" rows={d.funds} keyOf={(x) => x.fund} cols={[{ k: "fund", label: "Fund", f: (x) => <b className="font-medium">{x.fund}</b> }, { k: "holdings", label: "Holdings", r: true }, { k: "total_pct", label: "Covers", r: true, f: (x) => num(x.total_pct, 1) + "%" }, { k: "value", label: "Your value", r: true, f: (x) => inr(x.value, 0) }, { k: "uploaded", label: "Uploaded", f: (x) => day(x.uploaded) }, { k: "x", label: "", f: (x) => <Del path={`/mf/portfolio?fund=${encodeURIComponent(x.fund)}`} what={x.fund} /> }]} />
      {d.pairs.length ? d.pairs.map((p: Any) => <Fold key={p.a + p.b} title={<><b>{num(p.overlap, 1)}%</b> overlap: {p.a} and {p.b} ({p.common} common)</>}><Table label="Common shares" rows={p.top} keyOf={(x) => x.name} cols={[{ k: "name", label: "Share" }, { k: "a", label: "First fund", r: true, f: (x) => num(x.a) + "%" }, { k: "b", label: "Second fund", r: true, f: (x) => num(x.b) + "%" }]} /></Fold>) : <Note>Overlap dekhne ke liye ek aur fund ki file daalein.</Note>}
      {d.exposure.length > 0 && <><h3 className="text-sm font-semibold">What you really own, funds and direct shares together</h3><Table label="Look-through exposure" rows={d.exposure} max={12} keyOf={(x) => x.name} cols={[{ k: "name", label: "Company", f: (x) => <b className="font-medium">{x.name}</b> }, { k: "value", label: "Value", r: true, f: (x) => inr(x.value, 0) }, { k: "pct", label: "Share", r: true, f: (x) => num(x.pct, 1) + "%" }, { k: "sources", label: "Through", f: (x) => <span className="text-xs text-mute">{Object.keys(x.sources).join(", ")}</span> }]} /></>}
      <p className="text-xs text-mute">{d.note}</p></div> : <Empty title="No fund portfolio uploaded" />}</Load></Card>;
}

const bytes = (s: string) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const b64 = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
export function PushBox({ device }: { device: string }) {
  const q = useApi("/push"), can = window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window, toast = useToast(), [here, setHere] = useState<boolean | null>(null);
  useEffect(() => { if (can) navigator.serviceWorker.getRegistration().then((r) => r?.pushManager.getSubscription()).then((s) => setHere(!!s), () => setHere(false)); }, [can, q.data]);
  const on = useAct(async () => {
    if ((await Notification.requestPermission()) !== "granted") throw new Error("Browser ne notification ki permission nahi di. Address bar ke paas site settings mein Allow karein.");
    const reg = await Promise.race([navigator.serviceWorker.ready, new Promise<never>((_, no) => setTimeout(() => no(new Error("App ka background part abhi ready nahi hai. Page reload karke dobara try karein.")), 8000))]);
    const old = await reg.pushManager.getSubscription(); if (old) await old.unsubscribe();
    const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(q.data.key) }).catch(() => { throw new Error("Is browser ka push service connect nahi hua. Chrome, Edge, Firefox ya home screen par install kiya iPhone app try karein."); });
    return api("/push", { body: { endpoint: s.endpoint, p256dh: b64(s.getKey("p256dh")!), auth: b64(s.getKey("auth")!), device } });
  }, () => toast("Notifications on"));
  return <div className="space-y-2 rounded-lg border border-line p-3 md:col-span-2"><div className="flex flex-wrap items-center justify-between gap-2"><b className="text-[13px]">Browser and phone notifications</b><Btn disabled={!can || !q.data} busy={on.isPending} onClick={() => on.mutate(0)}><Bell size={14} />{here && q.data?.devices.length ? "Set up again" : "Turn on for this device"}</Btn></div>
    {!can && <p className="text-xs text-mute">Ye sirf HTTPS ya localhost par, notification support karne wale browser mein chalta hai. iPhone par pehle app ko Home Screen par add karein.</p>}
    <p className="text-xs text-mute">Message encrypt hokar aapke browser ki company (Google, Apple, Mozilla, Microsoft) ke push service se jata hai; wo use padh nahi sakti.</p>
    {q.data?.devices.map((x: Any) => <div key={x.id} className="flex items-center justify-between text-xs"><span>{x.device || "Device"} · added {day(x.added)}</span><Del path={`/push/${x.id}`} what={x.device || "device"} /></div>)}<Err e={on.error} /></div>;
}
