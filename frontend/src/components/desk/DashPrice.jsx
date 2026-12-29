import React, { useEffect, useRef } from "react";
import { createChart, createSeriesMarkers, CandlestickSeries, HistogramSeries, LineSeries, CrosshairMode } from "lightweight-charts";

const IST = 19800;                                  // the chart shows India time
const UP = "#2fcb84", DOWN = "#ff5f6d";

function ema(vals, p) {
  const k = 2 / (p + 1); let e = null;
  return vals.map((v, i) => { if (i === p - 1) e = vals.slice(0, p).reduce((a, b) => a + b, 0) / p; else if (i >= p) e = v * k + e * (1 - k); return e; });
}

/** Dashboard price chart: candles, volume, EMA 20 / 50, the paper trades as marks and the open trade's prices as lines.
 *  marks: [{ t, kind: "in"|"out"|"day", color, text }] with t in real seconds; lines: [{ price, color, title, dash }]. */
export default function DashPrice({ bars, tf, step, live, marks, lines }) {
  const box = useRef(null), a = useRef(null);
  useEffect(() => {
    const chart = createChart(box.current, {
      autoSize: true, layout: { background: { color: "transparent" }, textColor: "#9099a5", fontFamily: "JetBrains Mono, monospace", fontSize: 11 },
      grid: { vertLines: { color: "rgba(35,41,51,0.5)" }, horzLines: { color: "rgba(35,41,51,0.5)" } },
      rightPriceScale: { borderColor: "#232933", scaleMargins: { top: 0.08, bottom: 0.2 } }, timeScale: { borderColor: "#232933", timeVisible: true, secondsVisible: false, rightOffset: 4 },
      crosshair: { mode: CrosshairMode.Normal }, handleScroll: { vertTouchDrag: false },
    });
    const priceFormat = { type: "price", precision: 0, minMove: 1 };
    const line = (color) => chart.addSeries(LineSeries, { color, priceFormat, lineWidth: 1, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
    const e20 = line("rgba(247,178,31,0.75)"), e50 = line("rgba(144,153,165,0.75)");
    const candles = chart.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN, wickUpColor: UP, wickDownColor: DOWN, priceLineVisible: false, lastValueVisible: false, priceFormat });
    const vol = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.86, bottom: 0 } });
    a.current = { chart, candles, vol, e20, e50, marks: createSeriesMarkers(candles, []), lines: [], tf: null, livePx: null };
    return () => { chart.remove(); a.current = null; };
  }, []);

  useEffect(() => {
    const c = a.current;
    if (!c || !bars?.length) return;
    const t = (b) => b.t + IST;
    c.candles.setData(bars.map((b) => ({ time: t(b), open: b.o, high: b.h, low: b.l, close: b.c })));
    c.vol.setData(bars.map((b) => ({ time: t(b), value: b.v, color: b.c >= b.o ? "rgba(47,203,132,0.28)" : "rgba(255,95,109,0.28)" })));
    const cl = bars.map((b) => b.c);
    [[c.e20, ema(cl, 20)], [c.e50, ema(cl, 50)]].forEach(([s, v]) => s.setData(bars.map((b, i) => (v[i] == null ? null : { time: t(b), value: v[i] })).filter(Boolean)));
    if (c.tf !== tf) {
      const n = Math.min(bars.length, box.current.clientWidth < 520 ? 55 : 110);
      c.chart.timeScale().setVisibleLogicalRange({ from: bars.length - n, to: bars.length + 3 }); c.tf = tf;
    }
  }, [bars, tf]);

  useEffect(() => {
    const c = a.current;
    if (!c || !bars?.length) return;
    // a mark sits on the candle its moment belongs to; what happened before the first candle is not drawn
    const first = bars[0].t, last = bars[bars.length - 1].t;
    c.marks.setMarkers((marks || []).filter((m) => m.t >= first).map((m) => ({ time: Math.min(last, first + Math.floor((m.t - first) / step) * step) + IST, m }))
      .sort((x, y) => x.time - y.time).map(({ time, m }) => ({ time, color: m.color, text: m.text, size: 1, shape: m.kind === "in" ? "arrowDown" : "circle", position: m.kind === "out" ? "belowBar" : "aboveBar" })));
  }, [marks, bars, step]);

  useEffect(() => {
    const c = a.current;
    if (!c) return;
    c.lines.forEach((l) => c.candles.removePriceLine(l));
    c.lines = (lines || []).map((l) => c.candles.createPriceLine({ price: l.price, color: l.color, lineWidth: l.dash ? 1 : 2, lineStyle: l.dash ? 2 : 0, axisLabelVisible: true, title: l.title }));
  }, [lines]);

  useEffect(() => {
    const c = a.current;
    if (!c || !live) return;
    const o = { price: live, color: "#f0a000", lineWidth: 1, lineStyle: 1, axisLabelVisible: true, title: "" };
    if (c.livePx) c.livePx.applyOptions(o); else c.livePx = c.candles.createPriceLine(o);
  }, [live]);

  return <div ref={box} className="h-full min-h-[400px] w-full" data-testid="dash-price" role="img" aria-label={`BTC ${tf} candles with volume, EMA 20 and 50 and the practice trades`} />;
}
