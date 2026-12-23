import { Download, GripVertical, Printer, RotateCcw, Send, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { GridLayout, useContainerWidth } from "react-grid-layout";
import { Link, useSearchParams } from "react-router-dom";
import { api, day, download, inr, num, pct, short, today, useAct, useApi, when, type Any } from "../api";
import { Answer, Cal, cut, Daily, Donut, Draw, Equity, Flow, Growth, MarketMini, Monthly, NoPortfolio, PnLpct, RANGES, RiskBars, VsNifty, Warns, WinLoss } from "../parts";
import { Badge, Btn, Card, Check, cx, Empty, Err, Grid, Load, Modal, Note, Page, PnL, Skel, Spark, Sym, Table, Tabs, Tile } from "../ui";

const DEF: Any[] = [["growth", 0, 0, 8, 7], ["alloc", 8, 0, 4, 7], ["vs", 0, 7, 6, 7], ["cal", 6, 7, 6, 7], ["daily", 0, 14, 6, 6], ["monthly", 6, 14, 6, 6], ["equity", 0, 20, 6, 6], ["dd", 6, 20, 6, 6], ["sector", 0, 26, 5, 6], ["risk", 5, 26, 4, 6], ["market", 9, 26, 3, 6], ["wl", 0, 32, 4, 6], ["flow", 4, 32, 4, 6], ["up", 8, 32, 4, 6], ["watch", 0, 38, 12, 6]].map(([i, x, y, w, h]) => ({ i, x, y, w, h, minW: 3, minH: 4 }));
const NAMES: Any = { growth: "Portfolio growth", alloc: "Asset allocation", vs: "Portfolio vs NIFTY", cal: "P&L calendar", daily: "Daily P&L", monthly: "Monthly performance", equity: "Equity curve (net P&L)", dd: "Drawdown", sector: "Sector allocation", risk: "Risk distribution", market: "Market", wl: "Win / loss distribution", flow: "Cash flow", up: "Upcoming events", watch: "Watchlist" };

export function Overview() {
  const q = useApi("/portfolio"), fin = useApi("/finance"), set = useApi("/settings"), wl = useApi("/watchlist");
  const [r, setR] = useState("1Y"), [edit, setEdit] = useState(false), [cfg, setCfg] = useState<Any>(null), [pick, setPick] = useState(false);
  const { width, containerRef, mounted, measureWidth } = useContainerWidth({ measureBeforeMount: true });
  const save = useAct((v: Any) => api("/settings/dashboard", { method: "PUT", body: v }));
  useEffect(() => { if (set.data && !cfg) setCfg({ layout: set.data.values.dashboard.layout || DEF, hidden: set.data.values.dashboard.hidden || [] }); }, [set.data, cfg]);
  const wide = width >= 860, d = q.data, ready = !!q.data;
  useEffect(() => { const el = containerRef.current; if (!el) return; measureWidth(); const o = new ResizeObserver(() => measureWidth()); o.observe(el); return () => o.disconnect(); }, [ready, containerRef, measureWidth]);
  const year = today().slice(0, 4);
  const body = (k: string) => {
    const s = cut(d.series, r), t = d.totals;
    switch (k) {
      case "growth": return <Growth s={s} fill />;
      case "vs": return <VsNifty s={s} fill />;
      case "equity": return <Equity s={s} fill />;
      case "dd": return <Draw s={s} fill />;
      case "daily": return <Daily s={s} fill />;
      case "monthly": return <Monthly m={d.monthly.slice(-24)} fill />;
      case "cal": return <Cal s={d.series} year={year} fill />;
      case "alloc": return <Donut fill label="Allocation by stock" centre={short(t.current)} items={d.holdings.filter((h: Any) => h.value).map((h: Any) => ({ name: h.symbol, value: h.value, pct: h.weight })).sort((a: Any, b: Any) => b.value - a.value)} />;
      case "sector": return <Donut fill label="Allocation by sector" items={d.sectors} />;
      case "risk": return <RiskBars fill items={d.risk_mix} />;
      case "wl": return <WinLoss fill st={d.stats} trips={d.trips} />;
      case "flow": return <Flow fill m={d.monthly} mode={d.mode} />;
      case "market": return <MarketMini />;
      case "up": return d.upcoming.length ? <ul className="scroll h-full space-y-2 overflow-auto text-[13px]">{d.upcoming.map((e: Any, i: number) => <li key={i} className="rounded-lg bg-raise/60 px-3 py-2"><div className="flex justify-between gap-2"><b>{e.symbol}</b><span className="text-xs text-mute">{day(e.date)}</span></div><p className="truncate text-xs text-mute" title={e.title}>{e.kind}: {e.title}</p></li>)}</ul> : <p className="py-6 text-center text-[13px] text-mute">No dividends, results or corporate actions announced for your stocks in the next 45 days.</p>;
      case "watch": return wl.data?.length ? <Table label="Watchlist" rows={wl.data} cols={[{ k: "symbol", label: "Stock", f: (x) => <Sym s={x.symbol} name={x.name} /> }, { k: "p", label: "Price", r: true, f: (x) => num(x.quote?.price), sort: (x) => x.quote?.price }, { k: "d", label: "Day", r: true, f: (x) => <PnLpct v={x.quote?.pct} />, sort: (x) => x.quote?.pct }, { k: "m1", label: "1 month", r: true, f: (x) => pct(x.m1) }, { k: "tech_label", label: "Trend signals" }, { k: "risk", label: "Risk" }, { k: "spark", label: "30 days", f: (x) => <Spark data={x.spark} /> }]} /> : <p className="py-6 text-center text-[13px] text-mute">Open any stock and press Watch to follow it here.</p>;
    }
    return null;
  };
  const act = d && d.source !== "none" && <><Tabs label="Date range" tabs={RANGES} value={r} onChange={setR} />{edit ? <><Btn onClick={() => setPick(true)}>Widgets</Btn><Btn onClick={() => setCfg({ layout: DEF, hidden: [] })}><RotateCcw size={14} />Reset</Btn><Btn kind="pri" busy={save.isPending} onClick={() => save.mutate(cfg, { onSuccess: () => setEdit(false) })}>Save layout</Btn></> : <Btn onClick={() => (wide ? setEdit(true) : setPick(true))}><SlidersHorizontal size={14} />Customize</Btn>}</>;
  return (
    <Page title="Overview" sub={d?.as_of ? `Prices as of ${when(d.as_of)} · ${d.feed.kind === "eod" ? "NSE closing prices" : d.feed.provider}` : undefined} actions={act}>
      <Load q={q} h={420}>{(d) => d.source === "none" ? <><Card><NoPortfolio /></Card><div className="grid gap-4 lg:grid-cols-2"><Card title="Market"><MarketMini /></Card><Card title="Net worth">{fin.data?.net_worth != null ? <Tile label="Net worth" value={inr(fin.data.net_worth, 0)} big /> : <Empty title="Not set up" action={<Link to="/finance"><Btn>Open Personal Finance</Btn></Link>} />}</Card></div></> : <>
        <Warns w={d.warnings} />
        <Kpis d={d} nw={fin.data?.net_worth} />
        <Err e={save.error} />
        <div ref={containerRef}>
          {cfg && mounted ? (wide ? (
            <GridLayout width={width} layout={cfg.layout.filter((l: Any) => !cfg.hidden.includes(l.i))} gridConfig={{ cols: 12, rowHeight: 38, margin: [14, 14], containerPadding: [0, 0], maxRows: Infinity }} dragConfig={{ enabled: edit, handle: ".grab", bounded: false, threshold: 3 }} resizeConfig={{ enabled: edit, handles: ["se"] }}
              onLayoutChange={(l) => edit && setCfg((c: Any) => ({ ...c, layout: [...l.map(({ i, x, y, w, h }) => ({ i, x, y, w, h, minW: 3, minH: 4 })), ...c.layout.filter((x: Any) => c.hidden.includes(x.i))] }))}>
              {cfg.layout.filter((l: Any) => NAMES[l.i] && !cfg.hidden.includes(l.i)).map((l: Any) => <div key={l.i}><Card className={cx("h-full overflow-hidden", edit && "ring-1 ring-pri/50")} title={<span className={cx("flex items-center gap-1.5", edit && "grab cursor-move select-none")}>{edit && <GripVertical size={14} className="text-mute" />}{NAMES[l.i]}</span>} right={edit && <button type="button" aria-label={`Hide ${NAMES[l.i]}`} className="p-1 text-mute hover:text-ink" onClick={() => setCfg({ ...cfg, hidden: [...cfg.hidden, l.i] })}><X size={14} /></button>}>{body(l.i)}</Card></div>)}
            </GridLayout>
          ) : <div className="space-y-4">{cfg.layout.filter((l: Any) => NAMES[l.i] && !cfg.hidden.includes(l.i)).map((l: Any) => <Card key={l.i} title={NAMES[l.i]}><div style={l.i === "watch" || l.i === "market" ? undefined : { height: 250 }}>{body(l.i)}</div></Card>)}</div>) : <Skel h={400} />}
        </div>
      </>}</Load>
      {pick && cfg && <Modal title="Choose widgets" onClose={() => { setPick(false); if (!wide) save.mutate(cfg); }}><div className="grid gap-2.5 sm:grid-cols-2">{Object.entries(NAMES).map(([k, n]) => <Check key={k} label={n} checked={!cfg.hidden.includes(k)} onChange={(on: boolean) => setCfg({ ...cfg, hidden: on ? cfg.hidden.filter((x: string) => x !== k) : [...cfg.hidden, k] })} />)}</div><p className="mt-4 text-xs text-mute">On a large screen, drag a widget by its title and resize it from its corner.</p></Modal>}
    </Page>
  );
}
function Kpis({ d, nw }: { d: Any; nw: Any }) {
  const t = d.totals, s = d.stats, [all, setAll] = useState(false);
  const main = [["Net worth", nw == null ? "Not set up" : inr(nw, 0), , "Assets minus loans, from Personal Finance"], ["Current value", inr(t.current, 0), t.day, "Market value of holdings at the latest price", `${inr(t.day, 0)} (${pct(t.day_pct)}) latest session`], ["Invested", inr(t.invested, 0), , "Cost of shares you still hold (FIFO)"], ["Unrealised P&L", inr(t.unrealised, 0), t.unrealised, "Profit or loss on shares not sold yet", "not booked yet"], ["Realised P&L", inr(t.realised, 0), t.realised, "Booked profit or loss before charges", "before charges"], ["Net after charges", inr(t.net, 0), t.net, "Realised + unrealised + dividends − all charges", `${pct(t.total_return)} of all purchases`], ["XIRR", pct(t.xirr), , "Yearly return that accounts for when money went in and out"], ["Cash", inr(t.cash, 0), , "Known only when deposits and withdrawals are recorded"]];
  const more = [["This week", t.week], ["This month", t.month], ["This calendar year", t.year], ["This financial year", t.fy]].map(([a, b]) => [a, inr(b, 0), b, "Net P&L, deposits excluded", "net of charges"]);
  const rest = [["Brokerage", inr(t.brokerage)], ["Taxes and other charges", inr(t.taxes)], ["Total charges", inr(t.charges)], ["Dividends (estimated)", inr(t.dividends)], ["CAGR (time-weighted)", pct(t.cagr)], ["Max drawdown", pct(t.max_drawdown)], ["Current drawdown", pct(t.drawdown)], ["Win rate", s.win_rate == null ? "—" : `${num(s.win_rate, 1)}% of ${s.count}`], ["Average profit", inr(s.avg_profit)], ["Average loss", inr(s.avg_loss)], ["Portfolio exposure", t.exposure == null ? "—" : `${num(t.exposure, 1)}% invested`], ["Diversification", d.concentration.effective == null ? "—" : `Like ${num(d.concentration.effective, 1)} equal stocks`], ["Best holding", d.best ? `${d.best.symbol} ${pct(d.best.pct, 1)}` : "—"], ["Worst holding", d.worst ? `${d.worst.symbol} ${pct(d.worst.pct, 1)}` : "—"]];
  const T = ([l, v, dl, h, dt]: Any) => <Tile key={l} label={l} value={v} delta={dl} deltaText={dt} hint={h} />;
  return <div className="space-y-3"><div className="grid grid-cols-2 gap-3 md:grid-cols-4">{main.map(T)}</div><div className="grid grid-cols-2 gap-3 md:grid-cols-4">{more.map(T)}</div>{all && <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">{rest.map(T)}</div>}<Btn className="!whitespace-normal" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Fewer numbers" : "All numbers: charges, drawdown, win rate, diversification"}</Btn></div>;
}

const ASK = ["Mera aaj loss kyun hua?", "Mere portfolio mein sabse zyada risk kahan hai?", "Charges ke baad net profit kitna hai?", "Main kaunsi galti baar-baar kar raha hoon?", "RELIANCE kyun gira?", "TCS ki candle kya bata rahi hai?", "Mera portfolio diversified hai?", "Kya aaj trade avoid karna chahiye?", "Meri kaunsi strategy profitable hai?", "Market kaisa hai?"];
export function Analyst() {
  const [sp, setSp] = useSearchParams(), [t, setT] = useState(""), [log, setLog] = useState<Any[]>([]), end = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false), once = useRef(false);
  const st = useApi("/settings");
  const ask = async (text: string) => {
    if (!text.trim() || busy) return;
    setT(""); setBusy(true);
    setLog((l) => [...l, { me: text }]);
    try { const a = await api("/assistant", { body: { text, context: [...log].reverse().find((x) => x.a?.symbol)?.a.symbol } }); setLog((l) => [...l, { a }]); } catch (e) { setLog((l) => [...l, { e }]); } finally { setBusy(false); }
  };
  useEffect(() => { const x = sp.get("q"); if (x && !once.current) { once.current = true; setSp({}, { replace: true }); ask(x); } }, []);
  useEffect(() => { if (log.length) end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [log.length, busy]);
  const on = st.data?.claude_key && st.data?.values.assistant.claude;
  return (
    <Page title="AI Market Analyst" sub="Simple Hinglish answers. Every number is calculated by code from your data and NSE files, never made up by a language model." actions={<Badge tone={on ? "up" : "mute"}>{on ? "Claude explanations on" : "Built-in rules engine"}</Badge>}>
      <div className="mx-auto max-w-4xl space-y-4">
        {!log.length && <Card title="Try asking"><div className="flex flex-wrap gap-2">{ASK.map((x) => <Btn key={x} className="!whitespace-normal text-left" onClick={() => ask(x)}>{x}</Btn>)}</div></Card>}
        <div className="space-y-4" aria-live="polite">{log.map((x, i) => x.me ? <div key={i} className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-btn px-4 py-2 text-[13.5px] text-white">{x.me}</div> : x.e ? <Err key={i} e={x.e} /> : <Card key={i}><Answer a={x.a} /></Card>)}{busy && <Skel h={90} />}<div ref={end} className="h-16" /></div>
        <form onSubmit={(e) => { e.preventDefault(); ask(t); }} className="noprint sticky bottom-16 flex gap-2 rounded-xl border border-line bg-card p-2 shadow-lg lg:bottom-4"><input className="field" aria-label="Your question" placeholder="Ask about your portfolio or any NSE stock" value={t} maxLength={600} onChange={(e) => setT(e.target.value)} /><Btn kind="pri" type="submit" busy={busy} aria-label="Send"><Send size={15} /></Btn></form>
      </div>
    </Page>
  );
}

const KIND: Any = { premarket: "Pre-market brief", close: "Market close summary", weekly: "Weekly review" };
export function Reports() {
  const q = useApi("/reports"), [id, setId] = useState<number | null>(null), [err, setErr] = useState<Any>(null);
  const cur = id ?? q.data?.[0]?.id, r = useApi(cur ? `/reports/${cur}` : null);
  const mk = useAct((k: string) => api(`/reports/${k}`, { body: {} }), (x) => setId(x.id));
  const dl = (w: string) => download(`/export/${w}.csv`, `trademind-${w}.csv`).then(() => setErr(null), setErr);
  return (
    <Page title="Reports" sub="Automatic runs: pre-market 8:30, close summary after NSE publishes data in the evening, weekly review on Saturday. Market holidays are skipped." actions={Object.entries(KIND).map(([k, n]) => <Btn key={k} busy={mk.isPending && mk.variables === k} onClick={() => mk.mutate(k)}>Create {(n as string).toLowerCase()}</Btn>)}>
      <Err e={mk.error || err} />
      <div className="grid gap-4 lg:grid-cols-[250px_1fr]">
        <div className="noprint space-y-4">
          <Card title="Saved reports"><Load q={q}>{(l) => l.length ? <ul className="scroll max-h-80 space-y-1 overflow-auto">{l.map((x: Any) => <li key={x.id}><button type="button" aria-current={x.id === cur} onClick={() => setId(x.id)} className={cx("w-full rounded-lg px-2.5 py-1.5 text-left text-[13px]", x.id === cur ? "bg-pri/15 text-pri-ink" : "hover:bg-raise")}>{KIND[x.kind]}<span className="block text-[11px] text-mute">{day(x.date)}</span></button></li>)}</ul> : <p className="text-[13px] text-mute">None yet. Create one above.</p>}</Load></Card>
          <Card title="Export data (CSV)"><div className="flex flex-col gap-1.5">{[["trades", "All trades"], ["pnl", "Realised P&L"], ["holdings", "Holdings"], ["daily", "Daily P&L"], ["transactions", "Income and expenses"]].map(([k, n]) => <Btn key={k} onClick={() => dl(k)}><Download size={14} />{n}</Btn>)}</div></Card>
        </div>
        {cur ? <Load q={r} h={400}>{(x) => <Report x={x} />}</Load> : <Card><Empty title="No report selected" /></Card>}
      </div>
    </Page>
  );
}
function Report({ x }: { x: Any }) {
  const d = x.data, p = d.portfolio;
  const news = (l: Any[]) => (l.length ? <ul className="space-y-2 text-[13px]">{l.map((n, i) => <li key={i}>{n.symbol && <b>{n.symbol} </b>}{/^https?:/.test(n.link || "") ? <a href={n.link} target="_blank" rel="noopener noreferrer" className="hover:text-pri-ink">{n.headline}</a> : n.headline} <span className="text-[11px] text-mute">[{n.official ? "official" : "press"} · {when(n.at)}]</span></li>)}</ul> : <p className="text-[13px] text-mute">Nothing important found.</p>);
  return (
    <div className="min-w-0 space-y-4">
      <div className="flex items-center justify-between"><div><h2 className="text-lg font-semibold">{KIND[x.kind]}{d.session && ` for ${day(d.session)}`}</h2><p className="text-xs text-mute">Written {when(d.generated)} · prices {day(d.feed.last_eod)}</p></div><Btn className="noprint" onClick={() => print()}><Printer size={14} />Print / PDF</Btn></div>
      <Grid cols="grid-cols-2 xl:grid-cols-4">{d.indices.map((i: Any) => <Tile key={i.name} label={i.name} value={num(i.close)} delta={i.pct} />)}</Grid>
      {p.as_of && <Grid cols="grid-cols-2 xl:grid-cols-4"><Tile label="Portfolio value" value={inr(p.value, 0)} /><Tile label="Latest session" value={inr(p.day, 0)} delta={p.day_pct} /><Tile label="Net after charges" value={inr(p.net, 0)} />{x.kind === "weekly" && <Tile label="This week" value={inr(d.week_pnl, 0)} />}</Grid>}
      <div className="grid gap-4 xl:grid-cols-2">
        {d.risk_flags && <Card title="Risk on your portfolio">{d.risk_flags.length ? <ul className="space-y-1.5 text-[13px]">{d.risk_flags.map((f: string) => <li key={f}>⚠ {f}</li>)}</ul> : <p className="text-[13px] text-mute">No concentration or liquidity flag.</p>}<p className="mt-3 text-xs text-mute">{d.gap_note}</p></Card>}
        {d.breadth && <Card title="Market breadth"><p className="text-[13px]">{d.breadth.advances} stocks up, {d.breadth.declines} down. {num(d.breadth.above200, 1)}% trade above their 200-day average.</p></Card>}
        {(d.gainers || d.losers) && <Card title="Your movers"><Table label="Movers" rows={[...(d.gainers || []), ...(d.losers || [])]} cols={[{ k: "symbol", label: "Stock", f: (h) => <Sym s={h.symbol} /> }, { k: "day", label: "Day", r: true, f: (h) => <PnL v={h.day} p={h.pct} /> }]} empty="No holdings with a fresh price" /></Card>}
        <Card title="News on your stocks">{news(d.my_news)}</Card>
        <Card title="Important market news">{news(d.top_news)}</Card>
        <Card title="Next 7 days">{d.events.length || d.mpc.length ? <ul className="space-y-1.5 text-[13px]">{d.mpc.map((m: string) => <li key={m}><b>{day(m)}</b> RBI policy decision</li>)}{d.events.map((e: Any, i: number) => <li key={i}><b>{day(e.date)}</b> {e.symbol}: {e.title}</li>)}</ul> : <p className="text-[13px] text-mute">Nothing announced for your stocks or watchlist.</p>}</Card>
        {d.paper?.length > 0 && <Card title="Paper trading (virtual)"><Table label="Paper accounts" rows={d.paper} keyOf={(r) => r.name} cols={[{ k: "name", label: "Account" }, { k: "equity", label: "Equity", r: true, f: (a) => inr(a.equity, 0) }, { k: "day", label: "Day", r: true, f: (a) => <PnL v={a.day} /> }]} /></Card>}
        {d.research?.length > 0 && <Card title="Research list for next session" sub="Setups to study, not recommendations"><Table label="Research list" rows={d.research} cols={[{ k: "symbol", label: "Stock", f: (r) => <Sym s={r.symbol} name={r.industry} /> }, { k: "label", label: "Status" }, { k: "checks", label: "Evidence", r: true }]} /></Card>}
        {d.review && <Card title="Your trading this week"><p className="text-[13px]">{d.review.stats.count} closed trades, net <PnL v={d.review.net} />, previous week <PnL v={d.review.prev_net} />, charges {inr(d.review.charges)}.</p>{d.review.focus.map((f: Any) => <p key={f.key} className="mt-2 text-[13px]"><b>{f.title}:</b> {f.fact}</p>)}<h3 className="mt-3 text-xs font-semibold text-mute">Next week</h3><ul className="list-disc pl-5 text-[13px]">{d.review.actions.map((a: string) => <li key={a}>{a}</li>)}</ul></Card>}
      </div>
      <Note>Automatic summary from stored data. It is not a recommendation to buy or sell.</Note>
    </div>
  );
}
