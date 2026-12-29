import React, { useEffect, useRef, useState } from "react";

// The picture beside the sign-in form (owner, 24 Dec 2026: no live price or chart here). It shows what the site is for: many ideas come in as loose blocks, each is
// checked, and the few that are chosen link into one rising chain. A drawing, not data: no figure, no strategy and no result is on this page.
const STEPS = [["Ideas", "Every idea is welcome. Most look good at first."], ["Tested", "Checked on years of real prices, with all costs."],
  ["Watched live", "What is left has to hold up in today's market."], ["Chosen", "Only the strongest join, with the risk shown."]];
const GATES = [0.27, 0.52, 0.76], OPEN = [0.34, 0.21, 0.1], PASS = [0.55, 0.5, 0.75];
const COLORS = { dark: ["#7f90a6", "#38bdf8", "#f3e0b5", "#f7b21f"], light: ["#7c8da5", "#0284c7", "#a87b1e", "#d98a00"] };
const LOST = { dark: "#ff5f6d", light: "#d92b3c" };
const rgba = (h, a) => `rgba(${parseInt(h.slice(1, 3), 16)},${parseInt(h.slice(3, 5), 16)},${parseInt(h.slice(5, 7), 16)},${a})`;

// One loop: the four steps light up one after the other, two seconds each, and the end meets the start without a jump (owner's audit, 24 Dec 2026).
const T = 8, HOLD = T / 4, TAU = Math.PI * 2;
const clamp = (v) => Math.max(0, Math.min(1, v)), ease = (v) => { const x = clamp(v); return x * x * (3 - 2 * x); }, mod = (a, b) => ((a % b) + b) % b;
/** How strongly step k is lit at time t: up in a third of a second, down in a third, so one step hands over to the next. */
const glow = (t, k) => { const u = mod(t - k * HOLD + 0.17, T); return ease(u / 0.34) * (1 - ease((u - HOLD) / 0.34)); };

/** The chain's path, from the last gate to the edge: it climbs, with small dips on the way. */
const chainY = (x, H) => { const f = Math.max(0, (x - GATES[2]) / (1 - GATES[2])); return H * (0.5 - 0.37 * f - 0.035 * Math.sin(f * 11) * Math.min(1, f * 5)); };
/** Made-up price paths for the scenes behind the blocks (always the same ones). They are no market's price. */
const wave = (i) => Math.sin(i * 0.31) * 0.5 + Math.sin(i * 0.83 + 1.3) * 0.28 + Math.sin(i * 1.97 + 0.4) * 0.16 + Math.sin(i * 0.11 + 2) * 0.45;
const live = (t, u) => { const a = (TAU * t) / T; return Math.sin(a * 2 + u * 5.2) * 0.42 + Math.sin(a * 4 + u * 10.4 + 1.3) * 0.26 + Math.sin(a * 7 + u * 19 + 0.4) * 0.11; };

function block(g, x, y, s, turn, col, fill, alpha, base) {
  g.save(); g.translate(x, y); g.rotate(turn); g.globalAlpha = alpha; g.beginPath(); g.roundRect(-s / 2, -s / 2, s, s, s * 0.22);
  if (base) { g.fillStyle = base; g.fill(); }
  if (fill) { g.fillStyle = rgba(col, fill); g.fill(); }
  g.strokeStyle = col; g.lineWidth = Math.max(1.1, s * 0.12); g.stroke(); g.restore();
}

/** Every block of one loop, worked out once: its whole way through the gates, 30 points a second. The same loop then repeats for ever. */
function makeBlocks(H, small) {
  let r = 20261224; const rnd = () => { r = (r * 1664525 + 1013904223) >>> 0; return r / 4294967296; };
  const N = small ? 32 : 46, dt = 1 / 30, all = [], passed = [[], [], []];
  for (let n = 0; n < N; n++) {
    const d = { x: -0.03, y: H * (0.08 + 0.84 * rnd()), v: 0.062 + rnd() * 0.04, stage: 0, w: rnd() * TAU, a: (rnd() - 0.5) * 1.6, spin: (rnd() - 0.5) * 0.9, lost: 0, side: 1 };
    const b = { t0: ((n + rnd() * 0.8) / N) * T, s: (small ? 6 : 9) + rnd() * (small ? 3 : 6), way: [] };
    while (d.stage < 3 && d.lost < 1.1) {
      b.way.push([d.x, d.y, d.a, d.stage, d.lost]); d.w += dt * 1.1;
      if (d.lost) { d.lost += dt; d.x += d.v * dt * 0.25; d.y += dt * H * 0.07 * d.side; d.a += dt * 2.2 * d.side; continue; }
      const was = d.x, q = Math.min(2, d.stage); d.x += d.v * dt; d.a += d.spin * dt - (d.stage ? d.a * dt * d.stage * 0.9 : 0); if (d.stage) d.spin *= 1 - dt;
      d.y += (H * 0.5 - d.y) * Math.min(1, [0.03, 0.42, 0.75][q] * dt) + Math.sin(d.w) * dt * [5, 7, 11][q];
      const i = GATES.findIndex((x) => was < x && d.x >= x);
      if (i < 0) continue;
      if (rnd() < PASS[i] && Math.abs(d.y - H * 0.5) < H * OPEN[i] * 0.92) { d.stage = i + 1; passed[i].push(b.t0 + b.way.length * dt); } else { d.lost = 0.001; d.side = d.y < H * 0.5 ? -1 : 1; }
    }
    all.push(b);
  }
  return { all, passed };
}

function Flow({ light, H, focus, onFocus, onStep }) {
  const box = useRef(null), cv = useRef(null), mode = useRef({ light, focus });
  mode.current = { light, focus, onStep };
  useEffect(() => {
    const c = cv.current, g = c.getContext("2d"), still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let W = 0, raf = 0, last = 0, t = 0, set = null, tiny = null, told = -1, held = 0, hold = 0;
    const small = () => W < 520, SIZE = () => (small() ? 15 : 22), GAP = () => SIZE() * 1.75;
    const step = (dt) => { t = (t + dt) % T; const f = mode.current.focus; if (f != null) hold = f; held = clamp(held + (f == null ? -dt : dt) * 4); const k = Math.floor(mod(t + 0.12, T) / HOLD); if (k !== told) { told = k; mode.current.onStep(k); } };
    const draw = () => {
      const L = mode.current.light, C = COLORS[L ? "light" : "dark"], bad = LOST[L ? "light" : "dark"], bg = L ? "#f6f7fb" : "#0a0d11", nar = small();
      // lit(k): 0..1, the step that has its turn (or the one under the mouse). on(k): how visible its part is; the others stay clearly in view.
      const lit = [0, 1, 2, 3].map((k) => (still ? 1 : glow(t, k) * (1 - held) + (hold === k ? held : 0))), on = (k) => (L ? 0.5 : 0.46) + (L ? 0.5 : 0.54) * lit[k];
      const top = H * 0.06, low = H * 0.94, mid = H * 0.5, pad = nar ? 9 : 18;
      g.clearRect(0, 0, W, H);
      // a chart's grid under everything
      g.globalAlpha = 1; g.strokeStyle = L ? "rgba(15,23,42,.07)" : "rgba(255,255,255,.055)"; g.lineWidth = 1;
      for (let k = 0; k <= 4; k++) { const y = Math.round(top + ((low - top) * k) / 4) + 0.5; g.beginPath(); g.moveTo(GATES[0] * W, y); g.lineTo(W, y); g.stroke(); }
      // Tested: past candles. When it is their turn a scan line crosses and draws them afresh: the wick grows first, then the body
      {
        const a = GATES[0] * W + pad, b = GATES[1] * W - pad, n = nar ? 9 : 14, m = nar ? 2.4 : 1.6, cw = (b - a) / n, Y = (v) => mid - v * H * 0.3, run = 1.35, t0 = HOLD - 0.1, u = mod(t - t0, T), sx = a + (u / run) * (b - a);
        for (let i = 0; i < n; i++) {
          const o = wave(i * m + 3), e = wave((i + 1) * m + 3), x = a + (i + 0.5) * cw, v = still ? 9 : mod(t - t0 - ((i + 0.5) / n) * run, T), up = e >= o, hi = Math.max(o, e), lo = Math.min(o, e);
          const wick = ease(v / 0.32), body = ease((v - 0.14) / 0.38), gone = still ? 1 : 1 - ease((v - (T - 0.3)) / 0.28), fresh = 1 - clamp(v / 1.6);
          g.strokeStyle = g.fillStyle = up ? (L ? "#12915a" : "#2fcb84") : bad; g.lineWidth = nar ? 1 : 1.6; g.globalAlpha = gone * wick * Math.min(1, on(1) * 0.92 + fresh * 0.2);
          const wt = hi + 0.2 + 0.12 * Math.sin(i * 2.7), wb = lo - 0.18 - 0.1 * Math.cos(i * 1.9), wm = (wt + wb) / 2; g.beginPath(); g.moveTo(x, Y(wm + (wt - wm) * wick)); g.lineTo(x, Y(wm + (wb - wm) * wick)); g.stroke();
          if (body > 0) { const h = Math.max(3, Y(lo) - Y(hi)) * body, y = up ? Y(lo) - h : Y(hi); g.globalAlpha *= body; g.beginPath(); g.roundRect(x - cw * 0.31, y, cw * 0.62, h, 1.5); g.fill(); }
        }
        if (!still && u < run) { const A = Math.min(1, u / 0.12, (run - u) / 0.15), S = g.createLinearGradient(sx - 40, 0, sx, 0); S.addColorStop(0, rgba(C[1], 0)); S.addColorStop(1, rgba(C[1], 0.22)); g.globalAlpha = A; g.fillStyle = S; g.fillRect(Math.max(a, sx - 40), top, Math.min(40, sx - a), low - top); g.fillStyle = C[1]; g.fillRect(sx - 0.75, top, 1.5, low - top); }
      }
      // Watched live: the line is drawn from left to right on its turn, then keeps moving with a beating point at its end
      {
        const a = GATES[1] * W + pad, b = GATES[2] * W - (nar ? 14 : 30), t0 = 2 * HOLD - 0.1, Y = (x) => mid - live(t, (x - a) / (b - a)) * H * 0.42, v = still ? 9 : mod(t - t0, T);
        const line = (to, al) => { if (al <= 0 || to <= a) return; g.beginPath(); for (let x = a; x < to; x += 3) { if (x === a) g.moveTo(x, Y(x)); else g.lineTo(x, Y(x)); } g.lineTo(to, Y(to)); const S = g.createLinearGradient(a, 0, b, 0); S.addColorStop(0, rgba(C[2], 0.05)); S.addColorStop(0.35, rgba(C[2], 0.6)); S.addColorStop(1, rgba(C[2], 1)); g.globalAlpha = al * on(2); g.strokeStyle = S; g.lineJoin = g.lineCap = "round"; g.lineWidth = (nar ? 1.6 : 2.4) * (1 + 0.25 * lit[2]); g.stroke(); };
        const end = a + (b - a) * ease(v / 1.15); line(end, 1); if (v < 0.35) line(b, 1 - ease(v / 0.35));
        const beat = mod(t, 1), r = nar ? 2.4 : 4.4, ey = Y(end); g.globalAlpha = on(2) * ease(v / 0.2); g.fillStyle = C[2]; g.beginPath(); g.arc(end, ey, r, 0, TAU); g.fill();
        g.globalAlpha = (1 - beat) * 0.6 * on(2) * ease(v / 0.2); g.strokeStyle = C[2]; g.lineWidth = 1.2; g.beginPath(); g.arc(end, ey, r + beat * (nar ? 9 : 15), 0, TAU); g.stroke();
      }
      // each check is a soft beam with an opening, narrower every time; it brightens when a block goes through
      GATES.forEach((x, i) => {
        const px = x * W, o = H * OPEN[i], w = nar ? 14 : 26, hit = still ? 0 : Math.max(0, ...set.passed[i].map((p) => 1 - mod(t - p, T) * 1.5)), k = Math.min(1, 0.5 + 0.35 * hit + 0.5 * lit[i + 1]);
        for (const [a, b] of [[0, mid - o], [mid + o, H]]) {
          const G = g.createLinearGradient(0, a, 0, b), up = a === 0; G.addColorStop(up ? 0 : 1, rgba(C[i + 1], 0)); G.addColorStop(up ? 1 : 0, rgba(C[i + 1], (L ? 0.24 : 0.22) * k)); g.globalAlpha = 1; g.fillStyle = G; g.fillRect(px - w / 2, a, w, b - a);
          g.globalAlpha = k; g.fillStyle = C[i + 1]; g.fillRect(px - w / 2, up ? b - 2 : a, w, 2);
        }
      });
      for (const b of set.all) for (let age = mod(t - b.t0, T); age * 30 < b.way.length - 1; age += T) {
        const q = Math.floor(age * 30), z = age * 30 - q, A = b.way[q], B = b.way[q + 1], x = A[0] + (B[0] - A[0]) * z, y = A[1] + (B[1] - A[1]) * z, turn = A[2] + (B[2] - A[2]) * z, sg = A[3], lost = A[4] ? A[4] + z / 30 : 0, enter = clamp((x + 0.02) / 0.08);
        if (lost) { const e = clamp(1 - lost / 1.1); block(g, x * W, y, b.s * (0.45 + 0.55 * e), turn, bad, 0.18, e * 0.9 * Math.max(on(sg), on(sg + 1)), bg); } else block(g, x * W, y, b.s * (1 + sg * 0.16 + [0.22, 0.1, 0.1][sg] * lit[sg]), turn, C[sg], [0.12, 0.38, 0.62][sg] + [0.22, 0.12, 0.12][sg] * lit[sg], enter * on(sg), bg);
      }
      // the chain: linked blocks that move up along one path, a whole number of links in every loop
      const s = SIZE(), gap = GAP(), x0 = GATES[2] * W, n = Math.ceil((W - x0) / gap) + 1, P = [], roll = ((t / T) * Math.max(2, Math.round((W * 0.32) / gap)) * gap) % gap, warm = lit[3] * (still ? 0.6 : 0.72 + 0.28 * Math.sin((t - 3 * HOLD) * Math.PI));
      for (let i = 0; i <= n; i++) { const x = x0 + i * gap + roll; P.push([x, chainY(x / W, H), Math.min(1, (x - x0) / (gap * 0.9))]); }
      const G = g.createLinearGradient(0, H * 0.1, 0, H * 0.85); G.addColorStop(0, rgba(C[3], (L ? 0.1 : 0.09) + 0.12 * warm)); G.addColorStop(1, rgba(C[3], 0));
      g.globalAlpha = 1; g.fillStyle = G; g.beginPath(); g.moveTo(x0, H * 0.85); for (let x = x0; x <= W; x += 6) g.lineTo(x, chainY(x / W, H)); g.lineTo(W, H * 0.85); g.closePath(); g.fill();
      // Chosen: gold bars under the chain; on their turn they rise a little and give off a warm glow
      g.shadowColor = rgba(C[3], L ? 0.55 : 0.8);
      P.forEach(([x, y, a]) => { const h = (low - y - s) * (0.76 + 0.16 * lit[3]); if (h <= 0) return; const B = g.createLinearGradient(0, low - h, 0, low); B.addColorStop(0, rgba(C[3], 0.5 + 0.35 * warm)); B.addColorStop(1, rgba(C[3], 0.05 + 0.1 * warm)); g.globalAlpha = a * on(3); g.shadowBlur = 22 * warm; g.fillStyle = B; g.beginPath(); g.roundRect(x - s * 0.36, low - h, s * 0.72, h, 2); g.fill(); });
      P.forEach(([x, y, a], i) => {
        const q = P[i + 1]; g.shadowBlur = 14 * warm; if (q) { const an = Math.atan2(q[1] - y, q[0] - x), r = s * 0.56; g.globalAlpha = a * Math.min(1, on(3) + 0.25); g.strokeStyle = C[3]; g.lineWidth = s * 0.16; g.beginPath(); g.moveTo(x + Math.cos(an) * r, y + Math.sin(an) * r); g.lineTo(q[0] - Math.cos(an) * r, q[1] - Math.sin(an) * r); g.stroke(); }
        const an = Math.atan2(chainY((x + 4) / W, H) - y, 4); block(g, x, y, s * (0.5 + 0.5 * a), an, C[3], 0.92, a * Math.min(1, on(3) + 0.25)); g.shadowBlur = 0; block(g, x, y, s * 0.42 * a, an, L ? "#fff6df" : "#2a1c00", 0, a * 0.75);
      });
      g.shadowBlur = 0;
      // the right end fades out: the chain goes on
      g.globalAlpha = 1; const E = g.createLinearGradient(W * 0.93, 0, W, 0); E.addColorStop(0, "rgba(0,0,0,0)"); E.addColorStop(1, "rgba(0,0,0,1)"); g.globalCompositeOperation = "destination-out"; g.fillStyle = E; g.fillRect(W * 0.93, 0, W * 0.07 + 1, H); g.globalCompositeOperation = "source-over";
    };
    const size = () => { const r = Math.min(2, window.devicePixelRatio || 1); W = box.current.clientWidth; if (!W) return; if (tiny !== small()) { tiny = small(); set = makeBlocks(H, tiny); } c.width = W * r; c.height = H * r; g.setTransform(r, 0, 0, r, 0, 0); draw(); };
    size();
    // hidden (the other size's copy): nothing to draw and nothing to tell
    const loop = (now) => { const dt = Math.min(0.05, (now - (last || now)) / 1000); last = now; if (W) { step(dt); draw(); } raf = requestAnimationFrame(loop); };
    if (!still) raf = requestAnimationFrame(loop);
    const ro = new ResizeObserver(size); ro.observe(box.current);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, [H]);
  const pick = (e) => { const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width; onFocus(GATES.filter((v) => x > v - 0.02).length); };
  return <div ref={box} style={{ height: H }} onPointerMove={(e) => e.pointerType === "mouse" && pick(e)} onPointerLeave={() => onFocus(null)}><canvas ref={cv} style={{ width: "100%", height: H }} className="block" role="img" aria-label="Many loose blocks come in from the left. At each of three checks most of them are turned away. The chosen few link into one rising golden chain." data-testid="auth-flow" /></div>;
}

export default function StoryHero({ light }) {
  const [f, setF] = useState(null), [turn, setTurn] = useState(0), now = f ?? turn;
  const soft = light ? "text-slate-500" : "text-slate-400", strong = light ? "text-slate-900" : "text-slate-50", C = COLORS[light ? "light" : "dark"];
  return (
    <section data-testid="auth-hero" className="min-w-0">
      <h2 className={`auth-shine whitespace-nowrap text-[min(calc((100vw_-_32px)/14.8),32px)] font-bold leading-[1.12] tracking-tight sm:text-[38px] lg:text-[32px] xl:text-[47px] 2xl:text-[56px] ${light ? "auth-shine-light" : ""} ${strong}`}>Know the risk. Then the reward.</h2>
      <p className={`mt-2 hidden max-w-[60ch] text-[15px] leading-relaxed sm:block lg:mt-4 lg:text-[17px] ${soft}`}>Every strategy is studied for what it can lose before what it can make.</p>
      <div className="mt-3 hidden lg:mt-8 lg:block"><Flow light={light} H={320} focus={f} onFocus={setF} onStep={setTurn} /></div>
      <div className="mt-2 lg:hidden"><Flow light={light} H={140} focus={f} onFocus={setF} onStep={setTurn} /></div>
      {/* phone: one step at a time, in letters large enough to read */}
      <div className="mt-2 grid sm:hidden" data-testid="auth-step-phone">
        {STEPS.map(([t, s], i) => (
          <div key={t} aria-hidden={now !== i} className={`col-start-1 row-start-1 text-center transition-opacity duration-300 motion-reduce:transition-none ${now === i ? "opacity-100" : "opacity-0"}`}>
            <span className={`flex items-center justify-center gap-2 text-[16px] font-bold ${strong}`}><i className="h-3 w-3 rounded-[3px]" style={{ background: C[i] }} />{t}</span>
            <span className={`mt-0.5 block text-[14.5px] leading-snug ${light ? "text-slate-700" : "text-slate-300"}`}>{s}</span>
          </div>))}
      </div>
      <div className="relative mt-3 hidden sm:grid" style={{ gridTemplateColumns: "27fr 25fr 24fr 24fr" }} data-testid="auth-steps">
        {STEPS.map(([t, s], i) => (
          <button type="button" key={t} onMouseEnter={() => setF(i)} onMouseLeave={() => setF(null)} tabIndex={-1} className={`auth-step cursor-default self-start pr-3 text-left xl:pr-5 ${now === i ? "auth-step-on" : ""}`}>
            <span className={`flex items-center gap-2 whitespace-nowrap text-[15px] font-semibold xl:text-[17px] ${strong}`}><i className="h-2.5 w-2.5 shrink-0 rounded-[3px] xl:h-3 xl:w-3" style={{ background: C[i], boxShadow: now === i ? `0 0 12px ${C[i]}` : "none" }} />{t}</span>
            <span className={`mt-1 block text-[13.5px] leading-snug xl:text-[14.5px] ${light ? "text-slate-700" : "text-slate-300"}`}>{s}</span>
          </button>))}
      </div>
    </section>
  );
}
