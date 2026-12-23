import { Columns2, Eraser, Grid2x2, Maximize2, Minus, Pause, Play, Rewind, SkipForward, Square, SquareDashed, TrendingUp, Trash2, Type, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, num, pct, useApi, vol, type Any } from "../api";
import { KChart, type Draw } from "../kchart";
import { Badge, biasTone, Btn, Card, Check, cx, Err, Load, Page, Sel, Skel, SymbolPick } from "../ui";

export const TFS: [string, string][] = [["1m", "1m"], ["3m", "3m"], ["5m", "5m"], ["15m", "15m"], ["30m", "30m"], ["1h", "1h"], ["4h", "4h"], ["1d", "D"], ["1w", "W"], ["1M", "M"]];
const INTRA = new Set(["1m", "3m", "5m", "15m", "30m", "1h", "4h"]);
const TYPES = [["candle", "Candles"], ["ha", "Heikin Ashi"], ["ohlc", "OHLC bars"], ["line", "Line"], ["area", "Area"]];
const INDS: [string, string][] = [["ema:20", "EMA 20"], ["ema:50", "EMA 50"], ["ema:200", "EMA 200"], ["sma:50", "SMA 50"], ["sma:200", "SMA 200"], ["vwap", "VWAP"], ["bb", "Bollinger"], ["st", "Supertrend"], ["ichi", "Ichimoku"], ["rsi", "RSI"], ["macd", "MACD"], ["adx", "ADX"], ["atr", "ATR"], ["obv", "OBV"]];
const get = (k: string, d: Any) => { try { return JSON.parse(localStorage.getItem(k) || "") ?? d; } catch { return d; } };
const put = (k: string, v: Any) => localStorage.setItem(k, JSON.stringify(v));

export function CandleInfo({ symbol, date, tf, onClose }: { symbol: string; date: string; tf: string; onClose?: () => void }) {
  const q = useApi(`/candle/${encodeURIComponent(symbol)}?date=${date}&tf=${tf}`);
  return (
    <Load q={q} h={120}>{(x) => <div className="space-y-3 text-[13px]">
      <div className="flex items-center justify-between gap-2"><b>{symbol} · {x.date}</b><span className="flex items-center gap-2">{x.patterns.map((p: Any) => <Link key={p.key} to={`/academy/${p.key}`}><Badge tone={biasTone(p.bias)}>{p.name}</Badge></Link>)}{onClose && <button type="button" aria-label="Close candle details" onClick={onClose} className="text-mute hover:text-ink"><X size={16} /></button>}</span></div>
      <dl className="num grid grid-cols-3 gap-x-4 gap-y-1.5 sm:grid-cols-4">{[["Open", num(x.open)], ["High", num(x.high)], ["Low", num(x.low)], ["Close", num(x.close)], ["Change", pct(x.change_pct)], ["Volume", vol(x.volume)], ["Body", num(x.body)], ["Body % of range", num(x.body_pct, 1) + "%"], ["Upper wick", num(x.upper_wick)], ["Lower wick", num(x.lower_wick)]].map(([a, b]) => <div key={a}><dt className="text-[11px] text-mute">{a}</dt><dd>{b}</dd></div>)}</dl>
      <p>{x.explanation}</p><p className="text-mute">{x.context}</p>
    </div>}</Load>
  );
}

function Pane({ init, id, multi }: { init: string; id: number; multi: boolean }) {
  const [s, setS] = useState(init), [typed, setTyped] = useState(init), [tf, setTf] = useState("1d"), [type, setType] = useState("candle");
  const [ind, setInd] = useState<string[]>(() => get("tm-ind", ["ema:20", "ema:200"])), [opt, setOpt] = useState<Any>({ volume: true, zones: false, patterns: false, log: false });
  const [cmp, setCmp] = useState<string[]>([]), [ct, setCt] = useState(""), [cd, setCd] = useState<Any[]>([]), [ce, setCe] = useState<Any>(null);
  const [tool, setTool] = useState<Any>(""), [pick, setPick] = useState<Any>(null), [rp, setRp] = useState<number | null>(null), [run, setRun] = useState(false), [speed, setSpeed] = useState("600");
  const dk = `tm-draw:${s}:${tf}`, [draws, setDraws] = useState<Draw[]>([]);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { setS(init); setTyped(init); }, [init]);
  useEffect(() => { setDraws(get(dk, [])); setPick(null); setRp(null); setRun(false); setTool(""); }, [dk]);
  useEffect(() => { put("tm-ind", ind); }, [ind]);
  const q = useApi(s ? `/candles/${encodeURIComponent(s)}?tf=${tf}&ha=${type === "ha"}&ind=${ind.join(",")}` : null, { every: INTRA.has(tf) ? 60_000 : undefined });
  useEffect(() => {
    let on = true;
    setCe(null);
    Promise.all(cmp.map(async (x) => ({ name: x, data: (await api(`/candles/${encodeURIComponent(x)}?tf=${tf}`)).candles.map((k: Any) => ({ time: k.time, value: k.close })) }))).then((r) => on && setCd(r), (e) => on && (setCe(e), setCd([])));
    return () => { on = false; };
  }, [cmp.join(), tf]);
  const all: Any[] = q.data?.candles || [], n = rp ?? all.length;
  useEffect(() => { if (!run) return; const t = setInterval(() => setRp((x) => { if (x === null || x >= all.length) { setRun(false); return x; } return x + 1; }), +speed); return () => clearInterval(t); }, [run, speed, all.length]);
  // In replay nothing after the current bar is shown: no later candles, lines, patterns or levels.
  const view = useMemo(() => {
    const c = all.slice(0, n), end = c.at(-1)?.time, f = (l: Any[]) => (rp === null ? l : l.filter((x) => x.time <= end));
    return { c, lines: Object.fromEntries(Object.entries(q.data?.lines || {}).map(([k, l]) => [k, f(l as Any[])])), pats: opt.patterns ? f(q.data?.patterns || []).slice(-60).map((p: Any) => ({ ...p, text: p.name })) : [], zones: opt.zones && rp === null ? q.data?.zones : [], cmp: cd.map((x) => ({ ...x, data: x.data.filter((k: Any) => c.length && k.time >= c[0].time && k.time <= end) })) };
  }, [q.data, n, rp === null, opt.patterns, opt.zones, cd]);
  const T = (k: string, I: Any, l: string) => <button key={k} type="button" aria-pressed={tool === k} aria-label={l} title={l} onClick={() => setTool(tool === k ? "" : k)} className={cx("rounded-md p-1.5", tool === k ? "bg-pri/20 text-pri-ink" : "text-mute hover:text-ink")}><I size={16} /></button>;
  const save = (d: Draw[]) => { setDraws(d); put(dk, d); };
  return (
    <Card pad={false} className="overflow-hidden">
      <div ref={box} className="chartbox flex flex-col gap-2 p-3">
        <div className="flex flex-wrap items-end gap-2">
          <div className="w-44"><SymbolPick label={`Symbol${multi ? ` ${id + 1}` : ""}`} value={typed} onChange={setTyped} onPick={(x: string) => setS(x.toUpperCase())} /></div>
          <div className="w-32"><Sel label="Chart type" options={TYPES} value={type} onChange={setType} /></div>
          <div role="group" aria-label="Timeframe" className="scroll flex max-w-full overflow-x-auto rounded-lg border border-line bg-side p-1">{TFS.map(([k, l]) => <button key={k} type="button" aria-pressed={tf === k} onClick={() => { setTf(k); setPick(null); }} className={cx("min-h-7 rounded-md px-2 text-xs", tf === k ? "bg-raise text-ink" : "text-mute hover:text-ink")}>{l}</button>)}</div>
          <div className="flex rounded-lg border border-line p-1" role="group" aria-label="Drawing tools">{T("trend", TrendingUp, "Trendline: click two points")}{T("h", Minus, "Horizontal line")}{T("zone", SquareDashed, "Support / resistance zone: click two corners")}{T("text", Type, "Text note")}{T("erase", Eraser, "Erase one drawing: click it")}<button type="button" aria-label="Remove all drawings" title="Remove all drawings" disabled={!draws.length} onClick={() => save([])} className="rounded-md p-1.5 text-mute hover:text-ink"><Trash2 size={16} /></button></div>
          <div className="flex rounded-lg border border-line p-1" role="group" aria-label="Replay">
            {rp === null ? <button type="button" className="flex items-center gap-1 rounded-md px-2 py-1 text-xs text-mute hover:text-ink" disabled={all.length < 60} onClick={() => { setRp(Math.max(30, all.length - 120)); setPick(null); }}><Rewind size={15} />Replay</button> : <><button type="button" aria-label={run ? "Pause" : "Play"} className="rounded-md p-1.5 text-pri-ink" onClick={() => setRun(!run)}>{run ? <Pause size={16} /> : <Play size={16} />}</button><button type="button" aria-label="Next candle" className="rounded-md p-1.5 text-mute hover:text-ink" onClick={() => setRp(Math.min(all.length, n + 1))}><SkipForward size={16} /></button><select aria-label="Replay speed" className="bg-transparent text-xs" value={speed} onChange={(e) => setSpeed(e.target.value)}><option value="1200">Slow</option><option value="600">Normal</option><option value="200">Fast</option></select><button type="button" aria-label="Exit replay" className="rounded-md p-1.5 text-mute hover:text-ink" onClick={() => { setRp(null); setRun(false); }}><X size={16} /></button></>}
          </div>
          <button type="button" aria-label="Full screen" title="Full screen" className="ml-auto rounded-md p-2 text-mute hover:text-ink" onClick={() => (document.fullscreenElement ? document.exitFullscreen() : box.current?.requestFullscreen?.())}><Maximize2 size={16} /></button>
        </div>
        <details className="text-xs"><summary className="w-fit text-mute hover:text-ink">Indicators, levels and comparison ({ind.length + cmp.length + Object.values(opt).filter(Boolean).length} on)</summary>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2 rounded-lg bg-raise/50 p-3">{INDS.map(([k, l]) => <Check key={k} label={l} checked={ind.includes(k)} onChange={(v: boolean) => setInd(v ? [...ind, k] : ind.filter((x) => x !== k))} />)}{[["volume", "Volume"], ["zones", "Support / resistance"], ["patterns", "Candle patterns"], ["log", "Log scale"]].map(([k, l]) => <Check key={k} label={l} checked={opt[k]} onChange={(v: boolean) => setOpt({ ...opt, [k]: v })} />)}
            <div className="flex w-full flex-wrap items-end gap-2"><div className="w-44"><SymbolPick label="Compare with (max 3)" value={ct} onChange={setCt} placeholder="Stock or NIFTY 50" onPick={(x: string) => { if (cmp.length < 3 && x && !cmp.includes(x)) setCmp([...cmp, x.toUpperCase()]); setCt(""); }} /></div><Btn onClick={() => cmp.length < 3 && !cmp.includes("NIFTY 50") && setCmp([...cmp, "NIFTY 50"])}>+ NIFTY 50</Btn>{cmp.map((x) => <Btn key={x} onClick={() => setCmp(cmp.filter((y) => y !== x))}>{x} <X size={12} /></Btn>)}</div></div></details>
        <Err e={ce} />
        {rp !== null && <p className="text-xs text-warn">Replay: only data known on {String(view.c.at(-1)?.time)} is shown. Automatic support/resistance is hidden because it uses later prices.</p>}
        {!s ? <p className="py-10 text-center text-mute">Choose a symbol</p> : q.isError && !q.data ? <div className="py-6"><Err e={q.error} />{q.error.status === 409 && <p className="mt-2 text-xs"><Link className="text-pri-ink underline" to="/settings?tab=data">Open data source settings</Link></p>}</div> : !q.data ? <Skel h={multi ? 340 : 560} /> :
          <KChart label={`${s} ${tf}`} h={document.fullscreenElement ? "calc(100vh - 170px)" : multi ? 360 : 580} candles={view.c} type={type} lines={view.lines} volume={opt.volume} markers={view.pats} zones={view.zones} compare={view.cmp} log={opt.log} bars={160} intraday={INTRA.has(tf)} draws={draws} tool={tool} onDraw={save} pick={pick} onPick={(t) => setPick(t)} />}
        {q.data && <p className="text-[11px] text-mute">{q.data.source} · last bar {typeof q.data.last === "number" ? new Date(q.data.last * 1000).toISOString().slice(0, 16).replace("T", " ") : q.data.last}{q.data.kind !== "live" && " · not live"} · click a candle for details</p>}
        {pick && (INTRA.has(tf) ? <Intra k={all.find((x) => x.time === pick)} /> : <div className="rounded-lg border border-line p-3"><CandleInfo symbol={s} date={String(pick)} tf={tf} onClose={() => setPick(null)} /></div>)}
      </div>
    </Card>
  );
}
function Intra({ k }: { k: Any }) {
  if (!k) return null;
  const r = k.high - k.low, b = Math.abs(k.close - k.open);
  return <div className="rounded-lg border border-line p-3 text-[13px]"><b>{new Date(k.time * 1000).toISOString().slice(0, 16).replace("T", " ")}</b><p className="num mt-1">O {num(k.open)} · H {num(k.high)} · L {num(k.low)} · C {num(k.close)} · volume {vol(k.volume)} · body {r ? num((b / r) * 100, 0) : 0}% of range</p><p className="mt-1">{k.close > k.open ? "Is candle mein buyers haavi rahe: price open se upar band hua." : k.close < k.open ? "Is candle mein sellers haavi rahe: price open se neeche band hua." : "Open aur close barabar: buyers aur sellers mein balance."} Ek intraday candle akeli kaafi nahi hoti; volume aur bada timeframe bhi dekhein.</p></div>;
}
export default function Charts() {
  const { symbol } = useParams(), [lay, setLay] = useState<number>(() => get("tm-layout", 1));
  const wl = useApi("/watchlist");
  const syms = [symbol?.toUpperCase() || "NIFTY 50", ...(wl.data || []).map((x: Any) => x.symbol).filter((x: string) => x !== symbol), "RELIANCE", "TCS", "HDFCBANK"];
  return (
    <Page title="Advanced Charts" sub="Daily, weekly and monthly charts use official NSE files adjusted for splits and bonuses. Drawings are saved on this device." actions={<div role="group" aria-label="Layout" className="flex rounded-lg border border-line p-1">{([[1, Square, "One chart"], [2, Columns2, "Two charts"], [4, Grid2x2, "Four charts"]] as Any[]).map(([n, I, l]) => <button key={n} type="button" aria-label={l} title={l} aria-pressed={lay === n} onClick={() => { setLay(n); put("tm-layout", n); }} className={cx("rounded-md p-1.5", lay === n ? "bg-pri/20 text-pri-ink" : "text-mute")}><I size={17} /></button>)}</div>}>
      <div className={cx("grid gap-4", lay > 1 && "xl:grid-cols-2")}>{Array.from({ length: lay }, (_, i) => <Pane key={i} id={i} init={syms[i]} multi={lay > 1} />)}</div>
    </Page>
  );
}
