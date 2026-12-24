import React, { useEffect, useRef, useState } from "react";

// The picture beside the sign-in form (owner, 24 Dec 2026: no live price or chart here). It shows what the site is for: many ideas come in as loose blocks, each is
// checked, and the few that are chosen link into one rising chain. A drawing, not data: no figure, no strategy and no result is on this page.
const STEPS = [["Ideas", "Every idea is welcome. Most look good at first."], ["Tested", "Checked on years of real prices, with all costs."],
  ["Watched live", "What is left has to hold up in today's market."], ["Chosen", "Only the strongest join, with the risk in plain sight."]];
const GATES = [0.27, 0.52, 0.76], OPEN = [0.34, 0.21, 0.1], PASS = [0.55, 0.5, 0.75];
const COLORS = { dark: ["#5d6b7c", "#38bdf8", "#f3e0b5", "#f7b21f"], light: ["#94a3b8", "#0284c7", "#a87b1e", "#d98a00"] };
const LOST = { dark: "#ff5f6d", light: "#d92b3c" };
const rgba = (h, a) => `rgba(${parseInt(h.slice(1, 3), 16)},${parseInt(h.slice(3, 5), 16)},${parseInt(h.slice(5, 7), 16)},${a})`;

/** The chain's path, from the last gate to the edge: it climbs, with small dips on the way. */
const chainY = (x, H) => { const f = Math.max(0, (x - GATES[2]) / (1 - GATES[2])); return H * (0.5 - 0.37 * f - 0.035 * Math.sin(f * 11) * Math.min(1, f * 5)); };
/** A made-up price path for the scenes behind the blocks (always the same one). It is no market's price. */
const wave = (i) => Math.sin(i * 0.31) * 0.5 + Math.sin(i * 0.83 + 1.3) * 0.28 + Math.sin(i * 1.97 + 0.4) * 0.16 + Math.sin(i * 0.11 + 2) * 0.45;

function block(g, x, y, s, turn, col, fill, alpha, base) {
  g.save(); g.translate(x, y); g.rotate(turn); g.globalAlpha = alpha; g.beginPath(); g.roundRect(-s / 2, -s / 2, s, s, s * 0.22);
  if (base) { g.fillStyle = base; g.fill(); }
  if (fill) { g.fillStyle = rgba(col, fill); g.fill(); }
  g.strokeStyle = col; g.lineWidth = Math.max(1.1, s * 0.12); g.stroke(); g.restore();
}

function Flow({ light, H, focus, onFocus }) {
  const box = useRef(null), cv = useRef(null), mode = useRef({ light, focus });
  mode.current = { light, focus };
  useEffect(() => {
    const c = cv.current, g = c.getContext("2d"), still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let W = 0, raf = 0, last = 0, set = [], due = 0, roll = 0, clock = 0;
    const lit = [0, 0, 0], small = () => W < 520, SIZE = () => (small() ? 15 : 22), GAP = () => SIZE() * 1.75;
    const add = () => set.push({ x: -0.03, y: H * (0.08 + 0.84 * Math.random()), v: 0.062 + Math.random() * 0.04, stage: 0, w: Math.random() * 6.28, a: (Math.random() - 0.5) * 1.6, spin: (Math.random() - 0.5) * 0.9, lost: 0, s: (small() ? 6 : 9) + Math.random() * (small() ? 3 : 6) });
    const step = (dt) => {
      due += dt * (small() ? 4 : 5.6); roll += dt * W * 0.04; clock += dt;
      while (due > 1) { add(); due -= 1; }
      for (let i = 0; i < 3; i++) lit[i] = Math.max(0, lit[i] - dt * 1.5);
      for (const d of set) {
        d.w += dt * 1.1;
        if (d.lost) { d.lost += dt; d.x += d.v * dt * 0.25; d.y += dt * H * 0.07 * d.side; d.a += dt * 2.2 * d.side; continue; }
        const was = d.x; d.x += d.v * dt; d.a += (d.spin * dt) - (d.stage ? d.a * dt * d.stage * 0.9 : 0); if (d.stage) d.spin *= 1 - dt;
        d.y += (H * 0.5 - d.y) * Math.min(1, [0.03, 0.42, 0.75][Math.min(2, d.stage)] * dt) + Math.sin(d.w) * dt * [5, 7, 11][Math.min(2, d.stage)];
        const i = GATES.findIndex((x) => was < x && d.x >= x);
        if (i < 0) continue;
        if (Math.random() < PASS[i] && Math.abs(d.y - H * 0.5) < H * OPEN[i] * 0.92) { d.stage = i + 1; lit[i] = 1; } else { d.lost = 0.001; d.side = d.y < H * 0.5 ? -1 : 1; }
      }
      set = set.filter((d) => d.stage < 3 && d.lost < 1.1);
    };
    const draw = () => {
      const { light: L, focus: f } = mode.current, C = COLORS[L ? "light" : "dark"], bad = LOST[L ? "light" : "dark"], bg = L ? "#f6f7fb" : "#0a0d11", on = (k) => (f == null || f === k ? 1 : 0.2);
      g.clearRect(0, 0, W, H);
      const top = H * 0.06, low = H * 0.94, mid = (a, b) => (a + b) / 2;
      // a chart's grid under everything
      g.globalAlpha = 1; g.strokeStyle = L ? "rgba(15,23,42,.07)" : "rgba(255,255,255,.055)"; g.lineWidth = 1;
      for (let k = 0; k <= 4; k++) { const y = Math.round(top + ((low - top) * k) / 4) + 0.5; g.beginPath(); g.moveTo(GATES[0] * W, y); g.lineTo(W, y); g.stroke(); }
      // Tested: years of past candles, read again and again by a scan line
      { const a = GATES[0] * W + (small() ? 9 : 18), b = GATES[1] * W - (small() ? 9 : 18), n = small() ? 9 : 14, cw = (b - a) / n, sx = a + (((clock * 0.24) % 1.15) * (b - a)), Y = (v) => mid(top, low) - v * H * 0.3;
        for (let i = 0; i < n; i++) { const m = small() ? 2.4 : 1.6, o = wave(i * m + 3), e = wave((i + 1) * m + 3), x = a + (i + 0.5) * cw, near = Math.max(0, 1 - Math.max(0, sx - x) / ((b - a) * 0.5)) * (sx > x ? 1 : 0), up = e >= o; g.globalAlpha = ((L ? 0.34 : 0.26) + 0.62 * near) * on(1);
          g.strokeStyle = g.fillStyle = up ? (L ? "#12915a" : "#2fcb84") : bad; g.lineWidth = small() ? 1 : 1.6; g.beginPath(); g.moveTo(x, Y(Math.max(o, e) + 0.2 + 0.12 * Math.sin(i * 2.7))); g.lineTo(x, Y(Math.min(o, e) - 0.18 - 0.1 * Math.cos(i * 1.9))); g.stroke(); g.beginPath(); g.roundRect(x - cw * 0.31, Y(Math.max(o, e)), cw * 0.62, Math.max(3, Math.abs(Y(o) - Y(e))), 1.5); g.fill(); }
        if (sx < b) { const G = g.createLinearGradient(sx - 34, 0, sx, 0); G.addColorStop(0, rgba(C[1], 0)); G.addColorStop(1, rgba(C[1], 0.2)); g.globalAlpha = on(1); g.fillStyle = G; g.fillRect(Math.max(a, sx - 34), top, Math.min(34, sx - a), low - top); g.fillStyle = C[1]; g.fillRect(sx - 0.75, top, 1.5, low - top); } }
      // Watched live: a line that keeps moving, with a beating point at its end
      { const a = GATES[1] * W + (small() ? 9 : 18), b = GATES[2] * W - (small() ? 14 : 30), t = clock * 2.1, Y = (x) => mid(top, low) - wave(t + ((x - a) / (b - a)) * 10) * H * 0.3;
        g.beginPath(); for (let x = a; x <= b; x += 3) { if (x === a) g.moveTo(x, Y(x)); else g.lineTo(x, Y(x)); }
        const S = g.createLinearGradient(a, 0, b, 0); S.addColorStop(0, rgba(C[2], 0)); S.addColorStop(0.4, rgba(C[2], 0.45)); S.addColorStop(1, rgba(C[2], 0.9)); g.globalAlpha = on(2); g.strokeStyle = S; g.lineJoin = "round"; g.lineWidth = small() ? 1.6 : 2.6; g.stroke();
        const beat = clock % 1; g.fillStyle = C[2]; g.beginPath(); g.arc(b, Y(b), small() ? 2.4 : 4.4, 0, 6.29); g.fill(); g.globalAlpha = (1 - beat) * 0.6 * on(2); g.strokeStyle = C[2]; g.lineWidth = 1.2; g.beginPath(); g.arc(b, Y(b), 4 + beat * 16, 0, 6.29); g.stroke(); }
      // each check is a soft beam with an opening, narrower every time; it brightens when a block goes through
      GATES.forEach((x, i) => {
        const px = x * W, o = H * OPEN[i], w = small() ? 14 : 26, k = f === i + 1 ? 1 : 0.55 + 0.45 * lit[i];
        for (const [a, b] of [[0, H * 0.5 - o], [H * 0.5 + o, H]]) {
          const G = g.createLinearGradient(0, a, 0, b), up = a === 0; G.addColorStop(up ? 0 : 1, rgba(C[i + 1], 0)); G.addColorStop(up ? 1 : 0, rgba(C[i + 1], (L ? 0.24 : 0.2) * k)); g.globalAlpha = on(i + 1); g.fillStyle = G; g.fillRect(px - w / 2, a, w, b - a);
          g.globalAlpha = k * on(i + 1); g.fillStyle = C[i + 1]; g.fillRect(px - w / 2, up ? b - 2 : a, w, 2);
        }
      });
      for (const d of set) {
        const px = d.x * W, enter = Math.min(1, Math.max(0, (d.x + 0.02) / 0.08));
        if (d.lost) { const q = 1 - d.lost / 1.1; block(g, px, d.y, d.s * (0.45 + 0.55 * q), d.a, bad, 0.18, q * 0.9 * Math.max(on(d.stage), on(d.stage + 1)), bg); } else block(g, px, d.y, d.s * (1 + d.stage * 0.16), d.a, C[d.stage], [0.1, 0.38, 0.62][d.stage], enter * on(d.stage), bg);
      }
      // the chain: linked blocks that move up along one path
      const s = SIZE(), gap = GAP(), x0 = GATES[2] * W, n = Math.ceil((W - x0) / gap) + 1, P = [];
      for (let i = 0; i <= n; i++) { const x = x0 + i * gap + (roll % gap); P.push([x, chainY(x / W, H), Math.min(1, (x - x0) / (gap * 0.9))]); }
      const G = g.createLinearGradient(0, H * 0.1, 0, H * 0.85); G.addColorStop(0, rgba(C[3], L ? 0.14 : 0.13)); G.addColorStop(1, rgba(C[3], 0));
      g.globalAlpha = on(3); g.fillStyle = G; g.beginPath(); g.moveTo(x0, H * 0.85); for (let x = x0; x <= W; x += 6) g.lineTo(x, chainY(x / W, H)); g.lineTo(W, H * 0.85); g.closePath(); g.fill();
      // Chosen: gold bars that grow under the chain
      P.forEach(([x, y, a]) => { const h = (low - y - s) * 0.86; if (h > 0) { const B = g.createLinearGradient(0, low - h, 0, low); B.addColorStop(0, rgba(C[3], L ? 0.42 : 0.38)); B.addColorStop(1, rgba(C[3], 0.05)); g.globalAlpha = a * on(3); g.fillStyle = B; g.beginPath(); g.roundRect(x - s * 0.36, low - h, s * 0.72, h, 2); g.fill(); } });
      P.forEach(([x, y, a], i) => {
        const q = P[i + 1]; if (q) { const t = Math.atan2(q[1] - y, q[0] - x), r = s * 0.56; g.globalAlpha = a * on(3); g.strokeStyle = C[3]; g.lineWidth = s * 0.16; g.beginPath(); g.moveTo(x + Math.cos(t) * r, y + Math.sin(t) * r); g.lineTo(q[0] - Math.cos(t) * r, q[1] - Math.sin(t) * r); g.stroke(); }
        const t = Math.atan2(chainY((x + 4) / W, H) - y, 4); block(g, x, y, s * (0.5 + 0.5 * a), t, C[3], 0.92, a * on(3)); block(g, x, y, s * 0.42 * a, t, L ? "#fff6df" : "#2a1c00", 0, a * on(3) * 0.75);
      });
      // the right end fades out: the chain goes on
      g.globalAlpha = 1; const E = g.createLinearGradient(W * 0.93, 0, W, 0); E.addColorStop(0, "rgba(0,0,0,0)"); E.addColorStop(1, "rgba(0,0,0,1)"); g.globalCompositeOperation = "destination-out"; g.fillStyle = E; g.fillRect(W * 0.93, 0, W * 0.07 + 1, H); g.globalCompositeOperation = "source-over";
    };
    const size = () => { const r = Math.min(2, window.devicePixelRatio || 1); W = box.current.clientWidth; c.width = W * r; c.height = H * r; g.setTransform(r, 0, 0, r, 0, 0); if (still) draw(); };
    size(); for (let i = 0; i < 620; i++) step(0.033);
    const loop = (t) => { const dt = Math.min(0.05, (t - (last || t)) / 1000); last = t; step(dt); draw(); raf = requestAnimationFrame(loop); };
    if (still) draw(); else raf = requestAnimationFrame(loop);
    const ro = new ResizeObserver(size); ro.observe(box.current);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, [H]);
  const pick = (e) => { const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width; onFocus(GATES.filter((v) => x > v - 0.02).length); };
  return <div ref={box} style={{ height: H }} onPointerMove={(e) => e.pointerType === "mouse" && pick(e)} onPointerLeave={() => onFocus(null)}><canvas ref={cv} style={{ width: "100%", height: H }} className="block" role="img" aria-label="Many loose blocks come in from the left. At each of three checks most of them are turned away. The chosen few link into one rising golden chain." data-testid="auth-flow" /></div>;
}

export default function StoryHero({ light }) {
  const [f, setF] = useState(null);
  const soft = light ? "text-slate-600" : "text-slate-400", strong = light ? "text-slate-900" : "text-slate-50", C = COLORS[light ? "light" : "dark"];
  return (
    <section data-testid="auth-hero" className="min-w-0">
      <h2 className={`whitespace-nowrap text-[min(calc((100vw_-_32px)/14.8),32px)] font-bold leading-[1.12] tracking-tight sm:text-[38px] lg:text-[36px] xl:text-[47px] 2xl:text-[56px] ${strong}`}>Know the risk. Then the reward.</h2>
      <p className={`mt-2 hidden max-w-[56ch] text-[15px] leading-relaxed sm:block lg:mt-4 lg:text-[17px] ${soft}`}>Every strategy is studied for what it can lose before what it can make.</p>
      <div className="mt-3 hidden lg:mt-8 lg:block"><Flow light={light} H={320} focus={f} onFocus={setF} /></div>
      <div className="mt-2 lg:hidden"><Flow light={light} H={140} focus={f} onFocus={setF} /></div>
      <div className="relative mt-2 hidden sm:grid" style={{ gridTemplateColumns: "27fr 25fr 24fr 24fr" }}>
        {STEPS.map(([t, s], i) => (
          <button type="button" key={t} onMouseEnter={() => setF(i)} onMouseLeave={() => setF(null)} onFocus={() => setF(i)} onBlur={() => setF(null)} tabIndex={-1} className={`cursor-default self-start pr-4 text-left transition-opacity ${f != null && f !== i ? "opacity-45" : ""}`}>
            <span className={`flex items-center gap-2 text-[14px] font-semibold lg:text-[15px] ${strong}`}><i className="h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: C[i] }} />{t}</span>
            <span className={`mt-1 block text-[12.5px] leading-snug lg:text-[13px] ${soft}`}>{s}</span>
          </button>))}
      </div>
    </section>
  );
}
