import { BarChart, HeatmapChart, LineChart, PieChart, TreemapChart } from "echarts/charts";
import { AriaComponent, CalendarComponent, DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { Maximize2, Table2 } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { inr, NA, num, sgn, short, useUI, type Any } from "./api";
import { cx } from "./ui";

echarts.use([BarChart, LineChart, PieChart, HeatmapChart, TreemapChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, VisualMapComponent, CalendarComponent, MarkLineComponent, AriaComponent, CanvasRenderer]);

// Categorical order is fixed and was checked with a colour-vision validator on these card colours.
const CAT = { dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"], light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"] };
export const T = {
  dark: { card: "#111A2B", ink: "#F1F5F9", mute: "#94A3B8", line: "#1f2c44", raise: "#18233A", up: "#22C55E", down: "#EF4444", mid: "#2a3750", cat: CAT.dark },
  light: { card: "#FFFFFF", ink: "#0F172A", mute: "#51607A", line: "#E3E8F0", raise: "#EEF2F8", up: "#15803D", down: "#DC2626", mid: "#E3E8F0", cat: CAT.light },
};
export type Th = (typeof T)["dark"];
export const useTheme = (): Th => T[useUI().theme];
export const esc = (s: Any) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

export type Tab = { cols: string[]; rows: Any[][] };
export function Chart({ make, h = 260, label, table, onClick, tools = true, fill }: { make: (t: Th) => Any; h?: number; label: string; table?: Tab; onClick?: (p: Any) => void; tools?: boolean; fill?: boolean }) {
  const t = useTheme(), box = useRef<HTMLDivElement>(null), el = useRef<HTMLDivElement>(null), ch = useRef<Any>(null), click = useRef(onClick);
  const [tab, setTab] = useState(false);
  click.current = onClick;
  useEffect(() => {
    if (tab || !el.current) return;
    const c = echarts.init(el.current);
    ch.current = c;
    c.on("click", (p) => click.current?.(p));
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(el.current);
    return () => { ro.disconnect(); c.dispose(); ch.current = null; };
  }, [tab]);
  useEffect(() => { ch.current?.setOption({ animationDuration: 300, textStyle: { fontFamily: "Inter, system-ui, sans-serif" }, aria: { enabled: true, label: { description: label } }, ...make(t) }, true); });
  return (
    <div ref={box} className={cx("chartbox flex min-w-0 flex-col", fill && "h-full")}>
      {tools && <div className="noprint -mt-1 flex justify-end gap-1">
        {table && <button type="button" className="rounded p-1 text-mute hover:text-ink" aria-pressed={tab} title={tab ? "Show chart" : "Show as table"} aria-label={`${label}: ${tab ? "show chart" : "show as table"}`} onClick={() => setTab(!tab)}><Table2 size={14} /></button>}
        <button type="button" className="rounded p-1 text-mute hover:text-ink" title="Full screen" aria-label={`${label}: full screen`} onClick={() => (document.fullscreenElement ? document.exitFullscreen() : box.current?.requestFullscreen?.())}><Maximize2 size={14} /></button></div>}
      {tab && table ? <div className="scroll overflow-auto" style={{ maxHeight: h }}><table className="t"><thead><tr>{table.cols.map((c, i) => <th key={c} className={i ? "r" : ""}>{c}</th>)}</tr></thead><tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((x, j) => <td key={j} className={j ? "r num" : ""}>{x ?? NA}</td>)}</tr>)}</tbody></table></div>
        : <div ref={el} role="img" aria-label={label} className="min-h-0 w-full flex-1" style={fill ? { minHeight: 120 } : { minHeight: h }} />}
    </div>
  );
}

// ---- option builders ----
type S = { name: string; data: Any[]; area?: boolean; color?: string; dash?: boolean };
type Fm = (v: Any) => string;
export const base = (t: Th, f: Fm = (v) => num(v)) => ({
  color: t.cat, grid: { left: 6, right: 14, top: 28, bottom: 4, containLabel: true },
  tooltip: { trigger: "axis", confine: true, backgroundColor: t.raise, borderColor: t.line, textStyle: { color: t.ink, fontSize: 12 }, axisPointer: { type: "line", lineStyle: { color: t.mute, width: 1 } }, valueFormatter: (v: Any) => f(Array.isArray(v) ? v.at(-1) : v) },
});
const legend = (t: Th, show: boolean) => ({ show, top: 0, left: 0, icon: "roundRect", itemWidth: 12, itemHeight: 4, textStyle: { color: t.mute, fontSize: 12 }, type: "scroll" });
const xcat = (t: Th, x: Any[]) => ({ type: "category", data: x, axisLine: { lineStyle: { color: t.line } }, axisTick: { show: false }, axisLabel: { color: t.mute, fontSize: 11, hideOverlap: true } });
const yval = (t: Th, f: Fm) => ({ type: "value", scale: true, splitLine: { lineStyle: { color: t.line, width: 1 } }, axisLabel: { color: t.mute, fontSize: 11, formatter: f } });

export const line = (x: Any[], ss: S[], o: { f?: Fm; ax?: Fm; zero?: boolean; zoom?: boolean } = {}) => (t: Th) => ({
  ...base(t, o.f || inr), legend: legend(t, ss.length > 1), grid: { ...base(t).grid, top: ss.length > 1 ? 30 : 12, bottom: o.zoom ? 34 : 4 },
  xAxis: { ...xcat(t, x), boundaryGap: false }, yAxis: { ...yval(t, o.ax || o.f || short), scale: !o.zero },
  ...(o.zoom ? { dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 6, borderColor: t.line, backgroundColor: "transparent", fillerColor: t.mid + "88", handleStyle: { color: t.mute }, textStyle: { color: t.mute, fontSize: 10 }, dataBackground: { lineStyle: { color: t.line }, areaStyle: { color: t.line } } }] } : {}),
  series: ss.map((s, i) => ({ name: s.name, type: "line", data: s.data, showSymbol: x.length < 3, symbolSize: 8, connectNulls: true, lineStyle: { width: 2, type: s.dash ? "dashed" : "solid" }, itemStyle: { color: s.color || t.cat[i] }, areaStyle: s.area ? { opacity: 0.12 } : undefined, emphasis: { disabled: true } })),
});
export const bars = (x: Any[], ss: S[], o: { f?: Fm; ax?: Fm; signed?: boolean; stack?: boolean; horiz?: boolean; labels?: boolean } = {}) => (t: Th) => {
  const cat = { ...xcat(t, x), ...(o.horiz ? { inverse: true, axisLabel: { color: t.mute, fontSize: 11, width: 130, overflow: "truncate" } } : {}) }, val = { ...yval(t, o.ax || o.f || short), scale: false, ...(o.horiz ? { splitNumber: 3, ...(o.labels && ss.some((s) => s.data.some((v) => v < 0)) ? { min: (v: Any) => v.min * 1.5, max: (v: Any) => (v.max > 0 ? v.max * 1.25 : 0) } : {}), axisLabel: { color: t.mute, fontSize: 11, hideOverlap: true, formatter: (v: number) => (o.ax || o.f || short)(v) } } : {}) };
  const f = o.f || (o.signed ? sgn : inr);
  return {
    ...base(t, f), legend: legend(t, ss.length > 1), grid: { ...base(t).grid, top: ss.length > 1 ? 30 : 12, right: o.labels ? 56 : 14 }, xAxis: o.horiz ? val : cat, yAxis: o.horiz ? cat : val,
    tooltip: { ...base(t, f).tooltip, axisPointer: { type: "shadow", shadowStyle: { color: t.mute, opacity: 0.08 } } },
    series: ss.map((s, i) => ({ name: s.name, type: "bar", stack: o.stack ? "a" : undefined, barMaxWidth: 24, barGap: "10%", itemStyle: { color: s.color || t.cat[i], borderColor: t.card, borderWidth: o.stack ? 1 : 0 },
      label: o.labels ? { show: true, position: o.horiz ? "right" : "top", color: t.ink, fontSize: 11, formatter: (p: Any) => f(p.value) } : undefined,
      data: s.data.map((v) => ({ value: v, ...(o.labels && o.horiz && v < 0 ? { label: { position: "left" } } : {}), itemStyle: { borderRadius: o.stack ? 0 : o.horiz ? (v < 0 ? [4, 0, 0, 4] : [0, 4, 4, 0]) : v < 0 ? [0, 0, 4, 4] : [4, 4, 0, 0], ...(o.signed ? { color: v < 0 ? t.down : t.up } : {}) } })) })),
  };
};
/** Up to 8 slices keep their own colour; the rest fold into Other. */
export const donut = (items: { name: string; value: Any }[], centre?: string) => (t: Th) => {
  const it = items.filter((x) => +x.value > 0), top = it.length > 8 ? it.slice(0, 7) : it, rest = it.slice(top.length).reduce((a, x) => a + +x.value, 0);
  const all = rest ? [...top, { name: "Other", value: rest }] : top, tot = all.reduce((a, x) => a + +x.value, 0);
  return {
    color: t.cat, tooltip: { ...base(t).tooltip, trigger: "item", valueFormatter: undefined, formatter: (p: Any) => `${esc(p.name)}<br/><b>${inr(p.value, 0)}</b> · ${num(p.percent, 1)}%` },
    legend: { type: "scroll", orient: "vertical", right: 0, top: "middle", icon: "circle", itemWidth: 8, itemHeight: 8, textStyle: { color: t.mute, fontSize: 12, width: 165, overflow: "truncate" }, formatter: (n: string) => `${n}  ${num((+(all.find((x) => x.name === n)?.value || 0) / tot) * 100, 1)}%`, pageTextStyle: { color: t.mute }, pageIconColor: t.mute },
    media: [{ query: { maxWidth: 420 }, option: { series: [{ radius: ["32%", "48%"], center: ["21%", "50%"] }] } }, { option: { series: [{ radius: ["44%", "66%"], center: ["27%", "50%"] }] } }],
    series: [{ type: "pie", radius: ["44%", "66%"], center: ["27%", "50%"], label: { show: !!centre, position: "center", formatter: centre, color: t.ink, fontSize: 14, fontWeight: 600 }, emphasis: { scaleSize: 3 }, itemStyle: { borderColor: t.card, borderWidth: 2 }, data: all.map((x) => ({ name: x.name, value: +x.value })) }],
  };
};
export const calendar = (days: [string, number][], year: string) => (t: Th) => {
  const m = Math.max(1, ...days.map((d) => Math.abs(d[1])).sort((a, b) => a - b).slice(0, Math.ceil(days.length * 0.95)));
  return {
    tooltip: { ...base(t).tooltip, trigger: "item", valueFormatter: undefined, formatter: (p: Any) => `${p.value[0]}<br/><b>${sgn(p.value[1], 0)}</b>` },
    visualMap: { min: -m, max: m, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemWidth: 10, itemHeight: 120, text: ["Profit", "Loss"], textStyle: { color: t.mute, fontSize: 11 }, inRange: { color: [t.down, t.mid, t.up] } },
    calendar: { range: year, top: 22, left: 34, right: 6, bottom: 34, cellSize: ["auto", "auto"], splitLine: { lineStyle: { color: t.mute, width: 1, opacity: 0.35 } }, itemStyle: { color: "transparent", borderColor: t.card, borderWidth: 2 }, dayLabel: { firstDay: 1, color: t.mute, fontSize: 10, nameMap: ["S", "M", "T", "W", "T", "F", "S"] }, monthLabel: { color: t.mute, fontSize: 11 }, yearLabel: { show: false } },
    series: [{ type: "heatmap", coordinateSystem: "calendar", data: days }],
  };
};
export const matrix = (names: string[], m: Any[][]) => (t: Th) => ({
  tooltip: { ...base(t).tooltip, trigger: "item", valueFormatter: undefined, formatter: (p: Any) => `${esc(names[p.value[1]])} × ${esc(names[p.value[0]])}<br/><b>${num(p.value[2])}</b>` },
  grid: { left: 4, right: 4, top: 4, bottom: 44, containLabel: true }, xAxis: { ...xcat(t, names), axisLabel: { color: t.mute, fontSize: 10, rotate: 45, interval: 0 } }, yAxis: { ...xcat(t, names), inverse: true, axisLabel: { color: t.mute, fontSize: 10, interval: 0 } },
  visualMap: { min: -1, max: 1, orient: "horizontal", left: "center", bottom: 0, itemWidth: 10, itemHeight: 100, text: ["+1", "−1"], textStyle: { color: t.mute, fontSize: 11 }, inRange: { color: ["#e76624", t.mid, "#338ced"] } },
  series: [{ type: "heatmap", data: m.flatMap((r, i) => r.map((v, j) => [j, i, v])), itemStyle: { borderColor: t.card, borderWidth: 2 }, label: { show: names.length <= 8, color: t.ink, fontSize: 10, formatter: (p: Any) => num(p.value[2]) } }],
});
export const treemap = (rows: Any[], metric: string, cap: number) => (t: Th) => {
  const g: Record<string, Any[]> = {};
  rows.forEach((r) => (g[r.industry] ??= []).push(r));
  const mix = (v: number | null) => {
    if (v == null) return t.mid;
    const a = Math.min(1, Math.abs(v) / cap), c = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)), x = c(t.mid), y = c(v < 0 ? t.down : t.up), k = 0.1 + a * 0.62;
    return `rgb(${x.map((q, i) => Math.round(q + (y[i] - q) * k)).join(",")})`;
  };
  return {
    tooltip: { ...base(t).tooltip, trigger: "item", valueFormatter: undefined, formatter: (p: Any) => (p.data.s ? `<b>${esc(p.data.s)}</b> ${esc(p.data.full)}<br/>₹${num(p.data.price)} · ${p.data.v == null ? NA : (p.data.v > 0 ? "+" : "") + num(p.data.v) + "%"}<br/>Market cap ₹${num(p.value, 0)} Cr` : esc(p.name)) },
    series: [{ type: "treemap", roam: false, nodeClick: false, breadcrumb: { show: false }, left: 0, right: 0, top: 0, bottom: 0, visibleMin: 200,
      label: { color: t.ink, fontSize: 11, overflow: "truncate", formatter: (p: Any) => `${p.data.s ?? p.name}\n${p.data.v == null ? "" : (p.data.v > 0 ? "+" : "") + num(p.data.v) + "%"}` }, upperLabel: { show: true, height: 20, color: t.ink, fontSize: 11, fontWeight: 600 },
      itemStyle: { borderColor: t.card, borderWidth: 1, gapWidth: 1 }, levels: [{ itemStyle: { borderWidth: 0, gapWidth: 3 }, upperLabel: { show: false } }, { itemStyle: { borderColor: t.raise, borderWidth: 2, gapWidth: 1 } }],
      data: Object.entries(g).map(([name, l]) => ({ name, itemStyle: { color: t.raise }, children: l.map((r) => ({ name: r.symbol, s: r.symbol, full: r.name, price: r.price, v: r[metric], value: r.mcap, itemStyle: { color: mix(r[metric]) } })) })) }],
  };
};
export const spec = (c: Any) => (c.type === "donut" ? donut(c.x.map((n: string, i: number) => ({ name: n, value: c.series[0].data[i] }))) : c.type === "line" ? line(c.x, c.series, { f: (v) => num(v) }) : bars(c.x, c.series, { signed: c.signed, f: (v) => num(v), ax: (v) => num(v, 0) }));
export const specTable = (c: Any): Tab => ({ cols: ["", ...c.series.map((s: Any) => s.name)], rows: c.x.map((x: Any, i: number) => [x, ...c.series.map((s: Any) => num(s.data[i]))]) });
export const Box = ({ children }: { children: ReactNode }) => <div className="min-w-0">{children}</div>;
