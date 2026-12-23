import { AreaSeries, BarSeries, CandlestickSeries, createChart, createSeriesMarkers, CrosshairMode, HistogramSeries, LineSeries, PriceScaleMode, type IChartApi } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { num, vol, type Any } from "./api";
import { useTheme } from "./charts";
import { cx } from "./ui";

export type Draw = { id: number; k: "trend" | "h" | "zone" | "text"; p: { t: Any; v: number }[]; text?: string };
export type KP = {
  candles: Any[]; type?: string; lines?: Record<string, Any[]>; volume?: boolean; markers?: Any[]; zones?: Any[]; compare?: { name: string; data: Any[] }[]; h?: number | string; pick?: Any; onPick?: (t: Any) => void;
  draws?: Draw[]; tool?: Draw["k"] | "" | "erase"; onDraw?: (d: Draw[]) => void; bars?: number; log?: boolean; intraday?: boolean; label: string; still?: boolean;
};
const LN: Record<string, string> = { bb_upper: "Bollinger upper", bb_mid: "Bollinger mid", bb_lower: "Bollinger lower", st: "Supertrend", ichi_tenkan: "Tenkan", ichi_kijun: "Kijun", ichi_span_a: "Cloud A", ichi_span_b: "Cloud B", macd: "MACD", macd_signal: "Signal", macd_hist: "Histogram", rsi: "RSI 14", adx: "ADX 14", atr: "ATR 14", obv: "OBV" };
export const lineName = (k: string) => LN[k] || k.replace(":", " ").toUpperCase();
const PANE: Record<string, string> = { rsi: "rsi", macd: "macd", macd_signal: "macd", macd_hist: "macd", adx: "adx", atr: "atr", obv: "obv" };

/** Candlestick chart. Volume and oscillators get their own panes, so no price scale is ever shared with another unit. */
export function KChart(o: KP) {
  const t = useTheme(), box = useRef<HTMLDivElement>(null), ch = useRef<IChartApi | null>(null), main = useRef<Any>(null), cb = useRef(o), view = useRef<Any>(null);
  const [leg, setLeg] = useState<Any>(null), [, tick] = useState(0), [half, setHalf] = useState<{ t: Any; v: number } | null>(null);
  cb.current = o;
  const col = useRef<Record<string, string>>({});
  const key = Object.keys(o.lines || {}).join() + (o.compare || []).map((x) => x.name).join();
  useEffect(() => {
    const el = box.current!;
    const c = createChart(el, {
      autoSize: true, layout: { background: { color: "transparent" }, textColor: t.mute, fontSize: 11, panes: { separatorColor: t.line, separatorHoverColor: t.line }, attributionLogo: true },
      grid: { vertLines: { visible: false }, horzLines: { color: t.line } }, crosshair: { mode: CrosshairMode.Normal }, rightPriceScale: { borderColor: t.line, mode: o.compare?.length ? PriceScaleMode.Percentage : o.log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal },
      timeScale: { borderColor: t.line, timeVisible: !!o.intraday, rightOffset: 4 }, localization: { locale: "en-IN", priceFormatter: (v: number) => (Math.abs(v) >= 1e6 ? vol(v) : num(v)) }, handleScroll: !o.still, handleScale: !o.still,
    });
    ch.current = c;
    const ud = { upColor: t.up, downColor: t.down, wickUpColor: t.up, wickDownColor: t.down, borderVisible: false };
    const full = o.candles.filter((x) => x.open != null), closes = o.candles.map((x) => ({ time: x.time, value: x.close }));
    let s: Any;
    if (o.type === "line") { s = c.addSeries(LineSeries, { color: t.cat[0], lineWidth: 2 }); s.setData(closes); }
    else if (o.type === "area") { s = c.addSeries(AreaSeries, { lineColor: t.cat[0], topColor: t.cat[0] + "40", bottomColor: t.cat[0] + "05", lineWidth: 2 }); s.setData(closes); }
    else if (o.type === "ohlc") { s = c.addSeries(BarSeries, { upColor: t.up, downColor: t.down, thinBars: false }); s.setData(full); }
    else { s = c.addSeries(CandlestickSeries, ud); s.setData(full); }
    main.current = s;
    col.current = {};
    let i = 1;
    (o.compare || []).forEach((x) => { const k = t.cat[i++ % 8]; col.current["cmp:" + x.name] = k; c.addSeries(LineSeries, { color: k, lineWidth: 2, priceLineVisible: false, lastValueVisible: true }).setData(x.data as Any); });
    const panes: Record<string, number> = {};
    let n = 1;
    if (o.volume) { const v = c.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false }, n++); v.setData(o.candles.map((x, k) => ({ time: x.time, value: x.volume, color: (k && x.close < o.candles[k - 1].close ? t.down : t.up) + "99" })) as Any); }
    for (const [k, d] of Object.entries(o.lines || {})) {
      const p = PANE[k];
      let at = 0;
      if (p) { panes[p] ??= n++; at = panes[p]; }
      const cl = k === "macd_hist" ? t.mute : k.startsWith("bb_") ? t.cat[3] : p && k !== "macd_signal" ? t.cat[0] : k === "macd_signal" ? t.cat[1] : t.cat[i++ % 8];
      col.current[k] = cl;
      if (k === "macd_hist") { c.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, at).setData(d.map((x) => ({ ...x, color: (x.value < 0 ? t.down : t.up) + "99" }))); continue; }
      const l = c.addSeries(LineSeries, { color: cl, lineWidth: k === "bb_mid" ? 1 : 2, priceLineVisible: false, lastValueVisible: !!p, crosshairMarkerVisible: false }, at);
      l.setData(d as Any);
      if (k === "rsi") [30, 70].forEach((v) => l.createPriceLine({ price: v, color: t.mute, lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "" }));
    }
    c.panes().forEach((p, k) => p.setStretchFactor(k ? 1 : 4));
    if (o.markers?.length) createSeriesMarkers(s, o.markers.map((m) => ({ time: m.time, position: m.bias === "bearish" ? "aboveBar" : "belowBar", shape: m.bias === "bearish" ? "arrowDown" : m.bias === "bullish" ? "arrowUp" : "circle", color: m.bias === "bearish" ? t.down : m.bias === "bullish" ? t.up : t.mute, text: m.text ?? "" })));
    (o.zones || []).forEach((z) => s.createPriceLine({ price: z.price, color: z.kind === "support" ? t.up : t.down, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: `${z.kind === "support" ? "Support" : "Resistance"} ×${z.touches}` }));
    const N = o.candles.length;
    if (view.current && view.current.key === o.label) c.timeScale().setVisibleLogicalRange(view.current.r); else if (o.bars && N > o.bars) c.timeScale().setVisibleLogicalRange({ from: N - o.bars, to: N + 4 }); else c.timeScale().fitContent();
    const idx = new Map(o.candles.map((x) => [String(x.time), x]));
    c.subscribeCrosshairMove((e) => setLeg(e.time === undefined ? null : { c: idx.get(String(e.time)), v: Object.fromEntries(Object.entries(o.lines || {}).map(([k, d]) => [k, d.find((x) => x.time === e.time)?.value])) }));
    c.subscribeClick((e) => {
      const q = cb.current;
      if (e.time === undefined || !e.point) return;
      if (q.tool) return;
      q.onPick?.(e.time);
    });
    const re = () => { const r = c.timeScale().getVisibleLogicalRange(); if (r) view.current = { key: o.label, r }; tick((x) => x + 1); };
    c.timeScale().subscribeVisibleLogicalRangeChange(re);
    c.timeScale().subscribeSizeChange(re);
    setTimeout(re, 50);
    return () => { c.remove(); ch.current = null; main.current = null; };
  }, [o.candles, o.type, key, o.lines, o.volume, o.markers, o.zones, o.compare, o.log, t]);
  useEffect(() => { setHalf(null); }, [o.tool]);

  const c = ch.current, s = main.current;
  const X = (x: Any) => c?.timeScale().timeToCoordinate(x) ?? null, Y = (v: number) => s?.priceToCoordinate(v) ?? null;
  const place = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!c || !s || !o.tool) return;
    const b = e.currentTarget.getBoundingClientRect(), tm = c.timeScale().coordinateToTime(e.clientX - b.left), v = s.coordinateToPrice(e.clientY - b.top);
    if (o.tool === "erase" || tm === null || v === null) return;
    const p = { t: tm, v: +v }, add = (d: Partial<Draw>) => o.onDraw?.([...(o.draws || []), { id: Date.now(), k: o.tool as Any, p: [p], ...d }]);
    if (o.tool === "h") return add({});
    if (o.tool === "text") { const text = prompt("Note text")?.trim().slice(0, 80); return text ? add({ text }) : undefined; }
    if (!half) return setHalf(p);
    add({ p: [half, p] });
    setHalf(null);
  };
  const erase = (id: number) => o.tool === "erase" && o.onDraw?.(o.draws!.filter((d) => d.id !== id));
  const W = c ? c.timeScale().width() : 0, H = c?.panes()[0]?.getHeight() || 0;
  const last = o.candles.at(-1), L = leg?.c || (o.pick && o.candles.find((x) => x.time === o.pick)) || last, prev = L && o.candles[o.candles.indexOf(L) - 1];
  const ch1 = L && prev ? (L.close / prev.close - 1) * 100 : null;
  return (
    <div className="relative min-w-0" style={{ height: o.h ?? 380 }} role="group" aria-label={o.label}>
      <div ref={box} className="absolute inset-0" />
      {(o.draws?.length || o.tool) && c ? <svg width={W} height={H} onClick={place} className={cx("absolute top-0 left-0 z-10", o.tool ? "cursor-crosshair" : "pointer-events-none")} aria-label="Drawings">
        {half && <circle cx={X(half.t) ?? -9} cy={Y(half.v) ?? -9} r={4} fill={t.cat[3]} />}
        {(o.draws || []).map((d) => {
          const a = d.p[0], b = d.p[1], x1 = X(a.t), y1 = Y(a.v), x2 = b && X(b.t), y2 = b && Y(b.v), g = { stroke: t.cat[3], strokeWidth: 2, onClick: () => erase(d.id), style: o.tool === "erase" ? { pointerEvents: "all" as const, cursor: "pointer" } : undefined };
          if (d.k === "h") return y1 === null ? null : <g key={d.id} {...g}><line x1={0} x2={W} y1={y1} y2={y1} /><text x={6} y={y1 - 5} fill={t.ink} stroke="none" fontSize={11}>{num(a.v)}</text></g>;
          if (x1 === null || y1 === null) return null;
          if (d.k === "text") return <g key={d.id} {...g}><circle cx={x1} cy={y1} r={3} fill={t.cat[3]} /><text x={x1 + 7} y={y1 - 6} fill={t.ink} stroke="none" fontSize={12}>{d.text}</text></g>;
          if (x2 == null || y2 == null) return null;
          return d.k === "trend" ? <line key={d.id} x1={x1} y1={y1} x2={x2} y2={y2} {...g} /> : <rect key={d.id} x={Math.min(x1, x2)} y={Math.min(y1, y2)} width={Math.abs(x2 - x1)} height={Math.abs(y2 - y1)} {...g} strokeWidth={1} fill={t.cat[3]} fillOpacity={0.14} />;
        })}
      </svg> : null}
      {L && !o.still && <div className="num pointer-events-none absolute top-1 left-2 z-10 flex right-16 flex-wrap gap-x-3 text-[11px] text-mute">
        <span>{typeof L.time === "number" ? new Date(L.time * 1000).toISOString().slice(0, 16).replace("T", " ") : L.time}</span><span>O <b className="text-ink">{num(L.open)}</b></span><span>H <b className="text-ink">{num(L.high)}</b></span><span>L <b className="text-ink">{num(L.low)}</b></span><span>C <b className="text-ink">{num(L.close)}</b></span>{ch1 !== null && <span className={ch1 < 0 ? "text-down" : "text-up"}>{ch1 > 0 ? "+" : ""}{num(ch1)}%</span>}<span>Vol {vol(L.volume)}</span>
        {Object.keys(col.current).map((k) => <span key={k} className="flex items-center gap-1"><i className="inline-block h-0.5 w-3" style={{ background: col.current[k] }} />{k.startsWith("cmp:") ? k.slice(4) : lineName(k)}{leg?.v[k] !== undefined && <b className="text-ink">{num(leg.v[k])}</b>}</span>)}
      </div>}
    </div>
  );
}
