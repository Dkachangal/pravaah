/* ============================================================================
 * PRAVAAH CINEMA STAGE KIT v1.0 (720x1280 @ 60 FPS Editorial Motion Graphics)
 * Zero hardcoded templates — pure high-craft vector animation primitives that
 * Gemini's bespoke per-episode renderEpisode() code combines freely.
 * ============================================================================ */
(function () {
  "use strict";

  const W = 720;
  const H = 1280;

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function clamp01(v) { return clamp(v, 0, 1); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function easeOutCubic(t) { t = clamp01(t); return 1 - Math.pow(1 - t, 3); }
  function easeInOutCubic(t) { t = clamp01(t); return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
  function easeOutBack(t) {
    t = clamp01(t);
    const c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
  }
  function spring(t, freq, decay) {
    t = Math.max(0, t);
    return 1 - Math.exp(-(decay || 6) * t) * Math.cos((freq || 14) * t);
  }
  function hexToRgba(hex, a) {
    const s = String(hex || "#38bdf8").replace("#", "").trim();
    const full = s.length === 3 ? s.split("").map((c) => c + c).join("") : s.padEnd(6, "0").slice(0, 6);
    const n = parseInt(full, 16) || 0x38bdf8;
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${clamp01(a == null ? 1 : a)})`;
  }
  function mixHex(h1, h2, t) {
    t = clamp01(t);
    const parse = (h) => {
      const s = String(h || "#000000").replace("#", "").padEnd(6, "0").slice(0, 6);
      const n = parseInt(s, 16) || 0;
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    };
    const [r1, g1, b1] = parse(h1);
    const [r2, g2, b2] = parse(h2);
    const r = Math.round(lerp(r1, r2, t));
    const g = Math.round(lerp(g1, g2, t));
    const b = Math.round(lerp(b1, b2, t));
    return `rgb(${r},${g},${b})`;
  }

  // Deterministic pseudo-random dust particles for atmospheric depth
  const DUST = [];
  for (let i = 0; i < 42; i++) {
    const s = Math.sin(i * 127.1 + 311.7) * 43758.5453;
    const f1 = s - Math.floor(s);
    const s2 = Math.sin(i * 269.5 + 183.3) * 43758.5453;
    const f2 = s2 - Math.floor(s2);
    const s3 = Math.sin(i * 419.2 + 97.1) * 43758.5453;
    const f3 = s3 - Math.floor(s3);
    DUST.push({ x: f1 * W, y: f2 * H, r: 1.1 + f3 * 2.4, vy: -8 - f3 * 22, vx: (f1 - 0.5) * 14, a: 0.08 + f3 * 0.22 });
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    const rad = Math.min(r || 16, Math.abs(w) / 2, Math.abs(h) / 2);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  // ==========================================================================
  // 1. CINEMATIC BACKDROP & CAMERA
  // ==========================================================================
  function drawBackdrop(ctx, t, opts) {
    const o = opts || {};
    const top = o.top || "#070a14";
    const mid = o.mid || "#0d1326";
    const bottom = o.bottom || "#05070e";
    const accent = o.accent || "#38bdf8";
    const accent2 = o.accent2 || "#a855f7";
    const style = o.style || "noir_nebula";

    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, top);
    bg.addColorStop(0.52, mid);
    bg.addColorStop(1, bottom);
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    // Ambient breathing radial glow orbs
    const gx1 = W * 0.5 + Math.sin(t * 0.45) * 95;
    const gy1 = H * 0.36 + Math.cos(t * 0.35) * 55;
    const rg1 = ctx.createRadialGradient(gx1, gy1, 20, gx1, gy1, 460);
    rg1.addColorStop(0, hexToRgba(accent, 0.20));
    rg1.addColorStop(0.5, hexToRgba(accent, 0.05));
    rg1.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = rg1;
    ctx.fillRect(0, 0, W, H);

    const gx2 = W * 0.25 + Math.cos(t * 0.38) * 110;
    const gy2 = H * 0.68 + Math.sin(t * 0.42) * 65;
    const rg2 = ctx.createRadialGradient(gx2, gy2, 10, gx2, gy2, 380);
    rg2.addColorStop(0, hexToRgba(accent2, 0.14));
    rg2.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = rg2;
    ctx.fillRect(0, 0, W, H);

    // Subtle editorial architectural grid or radar rings
    if (style === "grid" || style === "lab" || style === "noir_nebula") {
      ctx.save();
      ctx.strokeStyle = hexToRgba(accent, style === "lab" ? 0.08 : 0.045);
      ctx.lineWidth = 1;
      const step = 60;
      const offY = (t * 14) % step;
      for (let x = 0; x <= W; x += step) {
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
      }
      for (let y = offY - step; y <= H; y += step) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
      }
      ctx.restore();
    } else if (style === "radar") {
      ctx.save();
      ctx.strokeStyle = hexToRgba(accent, 0.08);
      ctx.lineWidth = 1.2;
      for (let r = 90; r <= 480; r += 80) {
        ctx.beginPath(); ctx.arc(W * 0.5, H * 0.44, r + ((t * 18) % 80), 0, Math.PI * 2); ctx.stroke();
      }
      ctx.restore();
    } else if (style === "spotlight") {
      ctx.save();
      const beam = ctx.createLinearGradient(W * 0.5, 0, W * 0.5, H * 0.85);
      beam.addColorStop(0, hexToRgba(accent, 0.22));
      beam.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = beam;
      ctx.beginPath();
      ctx.moveTo(W * 0.32, 0);
      ctx.lineTo(W * 0.68, 0);
      ctx.lineTo(W * 0.94, H * 0.88);
      ctx.lineTo(W * 0.06, H * 0.88);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }

    // Floating bokeh dust motes
    ctx.save();
    for (let i = 0; i < DUST.length; i++) {
      const d = DUST[i];
      const px = ((d.x + t * d.vx) % W + W) % W;
      const py = ((d.y + t * d.vy) % H + H) % H;
      ctx.fillStyle = hexToRgba(i % 3 === 0 ? accent : "#ffffff", d.a);
      ctx.beginPath();
      ctx.arc(px, py, d.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawVignette(ctx, intensity) {
    const a = clamp01(intensity == null ? 0.55 : intensity);
    const vg = ctx.createRadialGradient(W * 0.5, H * 0.48, W * 0.25, W * 0.5, H * 0.5, H * 0.68);
    vg.addColorStop(0, "rgba(0,0,0,0)");
    vg.addColorStop(1, `rgba(2,4,10,${a})`);
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, W, H);
  }

  function withCamera(ctx, cam, fn) {
    const c = cam || {};
    const zoom = c.zoom == null ? 1.0 : c.zoom;
    const panX = c.panX || 0;
    const panY = c.panY || 0;
    const rot = c.rot || 0;
    const shake = c.shake || 0;
    const t = c.t || 0;
    const sx = shake > 0 ? Math.sin(t * 73.1) * shake : 0;
    const sy = shake > 0 ? Math.cos(t * 91.7) * shake : 0;
    ctx.save();
    ctx.translate(W * 0.5 + panX + sx, H * 0.46 + panY + sy);
    if (rot) ctx.rotate(rot);
    if (zoom !== 1) ctx.scale(zoom, zoom);
    ctx.translate(-W * 0.5, -H * 0.46);
    fn();
    ctx.restore();
  }

  // ==========================================================================
  // 2. EXPRESSIVE EDITORIAL VECTOR ACTORS (KURZGESAGT x DAN KOE NOIR STYLE)
  // ==========================================================================
  function drawPerson(ctx, x, y, opts) {
    const o = opts || {};
    const s = o.scale == null ? 1.0 : o.scale;
    const t = o.t || 0;
    const bodyColor = o.bodyColor || "#131c31";
    const rimColor = o.accent || "#38bdf8";
    const eyeColor = o.eyeColor || rimColor;
    const pose = o.pose || "neutral"; // neutral|thinking|isolated|phone|confident|reaching|guarded|turning_away
    const alpha = o.alpha == null ? 1.0 : o.alpha;
    const aura = o.aura == null ? 0.35 : o.aura;
    const flip = o.flip ? -1 : 1;
    const breathe = Math.sin(t * 2.4 + x * 0.01) * 3.0;
    const headTilt = pose === "thinking" ? 0.14 : (pose === "isolated" ? 0.18 : Math.sin(t * 1.1) * 0.04);
    const blink = (Math.sin(t * 0.9 + x * 0.02) > 0.975) ? 0.12 : 1.0;

    ctx.save();
    ctx.globalAlpha *= clamp01(alpha);
    ctx.translate(x, y);
    ctx.scale(s * flip, s);

    // Ambient halo glow behind figure
    if (aura > 0.01) {
      const hg = ctx.createRadialGradient(0, -55, 10, 0, -55, 130);
      hg.addColorStop(0, hexToRgba(rimColor, aura * 0.45));
      hg.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = hg;
      ctx.beginPath();
      ctx.arc(0, -55, 130, 0, Math.PI * 2);
      ctx.fill();
    }

    // Ground shadow ellipse
    ctx.fillStyle = "rgba(0,0,0,0.42)";
    ctx.beginPath();
    ctx.ellipse(0, 118, 56, 12, 0, 0, Math.PI * 2);
    ctx.fill();

    // Stylized sleek torso & shoulders (editorial vector silhouette with neon rim light)
    ctx.save();
    ctx.translate(0, breathe);
    ctx.fillStyle = bodyColor;
    ctx.strokeStyle = hexToRgba(rimColor, 0.85);
    ctx.lineWidth = 3.2;
    ctx.shadowColor = hexToRgba(rimColor, 0.45);
    ctx.shadowBlur = 16;

    const shoulderW = pose === "confident" ? 64 : (pose === "isolated" ? 46 : 54);
    const torsoTop = -44;
    const torsoBot = 95;
    ctx.beginPath();
    ctx.moveTo(-shoulderW * 0.72, torsoBot);
    ctx.quadraticCurveTo(-shoulderW, 20, -shoulderW * 0.9, torsoTop + 26);
    ctx.quadraticCurveTo(-shoulderW * 0.78, torsoTop, 0, torsoTop - 6);
    ctx.quadraticCurveTo(shoulderW * 0.78, torsoTop, shoulderW * 0.9, torsoTop + 26);
    ctx.quadraticCurveTo(shoulderW, 20, shoulderW * 0.72, torsoBot);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Subtle inner chest rim highlight
    ctx.shadowBlur = 0;
    ctx.strokeStyle = hexToRgba("#ffffff", 0.14);
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(-18, torsoTop + 14);
    ctx.quadraticCurveTo(0, torsoTop + 34, 18, torsoTop + 14);
    ctx.stroke();

    // Articulated arms based on pose
    ctx.strokeStyle = hexToRgba(rimColor, 0.9);
    ctx.lineWidth = 11;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    if (pose === "thinking") {
      ctx.beginPath(); ctx.moveTo(shoulderW * 0.72, torsoTop + 28); ctx.quadraticCurveTo(56, 22, 16, -54); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-shoulderW * 0.72, torsoTop + 28); ctx.quadraticCurveTo(-52, 42, -26, 68); ctx.stroke();
    } else if (pose === "phone") {
      ctx.beginPath(); ctx.moveTo(-shoulderW * 0.7, torsoTop + 30); ctx.quadraticCurveTo(-40, 38, -8, 12); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(shoulderW * 0.7, torsoTop + 30); ctx.quadraticCurveTo(44, 34, 12, 12); ctx.stroke();
      // Glowing miniature phone in hands
      ctx.save();
      ctx.shadowColor = rimColor; ctx.shadowBlur = 18;
      ctx.fillStyle = "#0ea5e9";
      roundRectPath(ctx, -12, -10, 24, 38, 5);
      ctx.fill();
      ctx.restore();
    } else if (pose === "reaching") {
      const reachY = -12 + Math.sin(t * 3) * 6;
      ctx.beginPath(); ctx.moveTo(shoulderW * 0.75, torsoTop + 26); ctx.quadraticCurveTo(85, 6, 118, reachY); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-shoulderW * 0.75, torsoTop + 30); ctx.lineTo(-shoulderW * 0.85, 76); ctx.stroke();
    } else if (pose === "guarded") {
      ctx.beginPath(); ctx.moveTo(-shoulderW * 0.72, torsoTop + 28); ctx.quadraticCurveTo(-48, 25, 22, 22); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(shoulderW * 0.72, torsoTop + 28); ctx.quadraticCurveTo(48, 36, -22, 34); ctx.stroke();
    } else if (pose === "confident") {
      ctx.beginPath(); ctx.moveTo(-shoulderW * 0.78, torsoTop + 26); ctx.quadraticCurveTo(-78, 25, -48, 62); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(shoulderW * 0.78, torsoTop + 26); ctx.quadraticCurveTo(78, 25, 48, 62); ctx.stroke();
    } else {
      ctx.beginPath(); ctx.moveTo(-shoulderW * 0.76, torsoTop + 30); ctx.quadraticCurveTo(-shoulderW * 0.88, 34, -shoulderW * 0.65, 82); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(shoulderW * 0.76, torsoTop + 30); ctx.quadraticCurveTo(shoulderW * 0.88, 34, shoulderW * 0.65, 82); ctx.stroke();
    }

    // Neck + Head
    ctx.save();
    ctx.translate(0, torsoTop - 36);
    ctx.rotate(headTilt);
    ctx.fillStyle = bodyColor;
    ctx.strokeStyle = hexToRgba(rimColor, 0.92);
    ctx.lineWidth = 3.2;
    ctx.shadowColor = hexToRgba(rimColor, 0.55);
    ctx.shadowBlur = 18;
    ctx.beginPath();
    ctx.arc(0, 0, 34, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Expressive glowing eyes (unless turning_away)
    if (pose !== "turning_away") {
      const lookX = clamp(o.lookX || 0, -8, 8);
      const lookY = clamp(o.lookY || 0, -5, 5);
      ctx.fillStyle = eyeColor;
      ctx.shadowColor = eyeColor;
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.ellipse(-11 + lookX, -2 + lookY, 4.4, 4.4 * blink, 0, 0, Math.PI * 2);
      ctx.ellipse(11 + lookX, -2 + lookY, 4.4, 4.4 * blink, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
    ctx.restore();
    ctx.restore();
  }

  // ==========================================================================
  // 3. PSYCHOLOGY & COGNITIVE STORYTELLING WIDGETS
  // ==========================================================================
  function drawBrain(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#38bdf8";
    const hot = o.hotColor || "#f43f5e";
    const activity = clamp01(o.activity == null ? 0.7 : o.activity);
    const pulse = 1 + Math.sin(t * 4.2) * 0.03 * activity;

    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(pulse, pulse);

    // Outer neural glow
    const rg = ctx.createRadialGradient(0, 0, r * 0.2, 0, 0, r * 1.65);
    rg.addColorStop(0, hexToRgba(accent, 0.28 * activity));
    rg.addColorStop(0.6, hexToRgba(hot, 0.10 * activity));
    rg.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = rg;
    ctx.beginPath(); ctx.arc(0, 0, r * 1.65, 0, Math.PI * 2); ctx.fill();

    // Dual stylized hemispheres (smooth organic curves)
    ctx.lineWidth = 3.2;
    ctx.strokeStyle = hexToRgba(accent, 0.9);
    ctx.fillStyle = "rgba(11,17,32,0.88)";
    ctx.shadowColor = hexToRgba(accent, 0.6);
    ctx.shadowBlur = 20;

    for (const side of [-1, 1]) {
      ctx.beginPath();
      ctx.moveTo(side * 4, -r * 0.85);
      ctx.bezierCurveTo(side * r * 0.72, -r * 0.95, side * r * 1.08, -r * 0.35, side * r * 0.92, r * 0.15);
      ctx.bezierCurveTo(side * r * 0.98, r * 0.68, side * r * 0.48, r * 0.92, side * 5, r * 0.72);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // Internal neural nodes & firing synapses
    ctx.shadowBlur = 0;
    const nodes = [
      [-0.45, -0.45], [-0.62, -0.05], [-0.38, 0.32], [-0.22, -0.15],
      [0.45, -0.45], [0.62, -0.05], [0.38, 0.32], [0.22, -0.15],
      [0.0, 0.08], [0.0, -0.48],
    ].map(([nx, ny]) => [nx * r, ny * r]);

    const edges = [[0,1],[1,2],[0,3],[3,2],[3,9],[4,5],[5,6],[4,7],[7,6],[7,9],[3,8],[7,8],[2,8],[6,8]];
    for (let i = 0; i < edges.length; i++) {
      const [a, b] = edges[i];
      const [x1, y1] = nodes[a];
      const [x2, y2] = nodes[b];
      ctx.strokeStyle = hexToRgba(accent, 0.32);
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();

      // Traveling synaptic spark
      const p = (t * (1.2 + (i % 3) * 0.45) + i * 0.27) % 1;
      const sx = lerp(x1, x2, p);
      const sy = lerp(y1, y2, p);
      const isHot = (i % 3 === 0);
      ctx.fillStyle = isHot ? hot : accent;
      ctx.shadowColor = isHot ? hot : accent;
      ctx.shadowBlur = 10;
      ctx.beginPath(); ctx.arc(sx, sy, 3.6, 0, Math.PI * 2); ctx.fill();
    }

    for (let i = 0; i < nodes.length; i++) {
      const [nx, ny] = nodes[i];
      const glow = 0.5 + 0.5 * Math.sin(t * 5 + i * 1.3);
      const col = (i === 8 && o.hotCore !== false) ? hot : accent;
      ctx.fillStyle = col;
      ctx.shadowColor = col;
      ctx.shadowBlur = 12 * glow;
      ctx.beginPath(); ctx.arc(nx, ny, 4.5 + glow * 2.5, 0, Math.PI * 2); ctx.fill();
    }
    ctx.restore();
  }

  function drawEye(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const accent = o.accent || "#38bdf8";
    const lookX = clamp(o.lookX || 0, -1, 1) * r * 0.36;
    const lookY = clamp(o.lookY || 0, -1, 1) * r * 0.22;
    const open = clamp01(o.open == null ? 1.0 : o.open);
    const pupilR = r * clamp(o.pupilScale == null ? 0.22 : o.pupilScale, 0.1, 0.38);

    ctx.save();
    ctx.translate(cx, cy);
    const h = Math.max(2, r * 0.58 * open);

    // Almond eye clip path
    ctx.beginPath();
    ctx.moveTo(-r, 0);
    ctx.quadraticCurveTo(0, -h * 1.85, r, 0);
    ctx.quadraticCurveTo(0, h * 1.85, -r, 0);
    ctx.closePath();

    ctx.save();
    ctx.clip();
    ctx.fillStyle = "#e2e8f0";
    ctx.fillRect(-r, -r, r * 2, r * 2);

    // Iris gradient
    const ix = lookX, iy = lookY;
    const ig = ctx.createRadialGradient(ix, iy, pupilR * 0.5, ix, iy, r * 0.48);
    ig.addColorStop(0, accent);
    ig.addColorStop(0.65, hexToRgba(accent, 0.78));
    ig.addColorStop(1, "#0b1120");
    ctx.fillStyle = ig;
    ctx.beginPath(); ctx.arc(ix, iy, r * 0.48, 0, Math.PI * 2); ctx.fill();

    // Pupil + crisp specular catchlight
    ctx.fillStyle = "#030712";
    ctx.beginPath(); ctx.arc(ix, iy, pupilR, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,0.92)";
    ctx.beginPath(); ctx.arc(ix - pupilR * 0.42, iy - pupilR * 0.42, Math.max(3, pupilR * 0.28), 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    // Luminous eyelid contour
    ctx.strokeStyle = accent;
    ctx.lineWidth = 4;
    ctx.shadowColor = accent;
    ctx.shadowBlur = 18;
    ctx.stroke();
    ctx.restore();
  }

  function drawPhoneChat(ctx, cx, cy, w, h, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#38bdf8";
    const header = o.header || "Alex";
    const status = o.status || "Active now";
    const messages = Array.isArray(o.messages) ? o.messages : [];
    const typing = Boolean(o.typing);

    const x = cx - w * 0.5;
    const y = cy - h * 0.5;

    ctx.save();
    // Phone chassis
    ctx.shadowColor = hexToRgba(accent, 0.35);
    ctx.shadowBlur = 32;
    ctx.fillStyle = "#0b1120";
    ctx.strokeStyle = hexToRgba(accent, 0.65);
    ctx.lineWidth = 3;
    roundRectPath(ctx, x, y, w, h, 34);
    ctx.fill();
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Top notch & header
    ctx.fillStyle = "#020617";
    roundRectPath(ctx, cx - 54, y + 12, 108, 18, 9);
    ctx.fill();

    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 22px 'Noto Sans', 'DejaVu Sans', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(header, cx, y + 58);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "500 14px 'Noto Sans', 'DejaVu Sans', sans-serif";
    ctx.fillText(status, cx, y + 78);

    ctx.strokeStyle = "rgba(148,163,184,0.16)";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x + 18, y + 92); ctx.lineTo(x + w - 18, y + 92); ctx.stroke();

    // Animated chat bubbles
    let curY = y + 114;
    ctx.font = "600 18px 'Noto Sans', 'DejaVu Sans', sans-serif";
    for (let i = 0; i < messages.length; i++) {
      const m = messages[i];
      if (m.showAt != null && t < m.showAt) continue;
      const p = m.showAt != null ? easeOutBack(clamp01((t - m.showAt) / 0.35)) : 1;
      const isMe = m.from === "me";
      const txt = String(m.text || "");
      const maxBW = w * 0.72;
      const lines = wrapText(ctx, txt, maxBW - 28);
      const bh = lines.length * 24 + 22;
      const bw = Math.min(maxBW, Math.max(...lines.map((l) => ctx.measureText(l).width)) + 32);
      const bx = isMe ? (x + w - 20 - bw) : (x + 20);

      ctx.save();
      ctx.translate(bx + (isMe ? bw : 0), curY + bh * 0.5);
      ctx.scale(p, p);
      ctx.translate(-(bx + (isMe ? bw : 0)), -(curY + bh * 0.5));
      ctx.fillStyle = isMe ? accent : "#1e293b";
      roundRectPath(ctx, bx, curY, bw, bh, 16);
      ctx.fill();

      ctx.fillStyle = isMe ? "#020617" : "#f1f5f9";
      ctx.textAlign = "left";
      for (let li = 0; li < lines.length; li++) {
        ctx.fillText(lines[li], bx + 16, curY + 27 + li * 24);
      }
      ctx.restore();
      curY += bh + 12;
      if (m.receipt) {
        ctx.fillStyle = "#64748b";
        ctx.font = "600 13px 'Noto Sans', 'DejaVu Sans', sans-serif";
        ctx.textAlign = isMe ? "right" : "left";
        ctx.fillText(m.receipt, isMe ? (x + w - 24) : (x + 24), curY + 2);
        curY += 18;
        ctx.font = "600 18px 'Noto Sans', 'DejaVu Sans', sans-serif";
      }
    }

    if (typing) {
      const bx = x + 20;
      ctx.fillStyle = "#1e293b";
      roundRectPath(ctx, bx, curY, 74, 38, 16);
      ctx.fill();
      for (let d = 0; d < 3; d++) {
        const dy = Math.sin(t * 7 - d * 1.1) * 4;
        ctx.fillStyle = "#94a3b8";
        ctx.beginPath(); ctx.arc(bx + 22 + d * 15, curY + 19 + dy, 4.2, 0, Math.PI * 2); ctx.fill();
      }
    }
    ctx.restore();
  }

  function drawCard(ctx, cx, cy, w, h, opts) {
    const o = opts || {};
    const accent = o.accent || "#38bdf8";
    const title = String(o.title || "").trim();
    const value = String(o.value || "").trim();
    const subtitle = String(o.subtitle || "").trim();
    const alpha = o.alpha == null ? 1 : o.alpha;
    const progress = o.progress; // optional 0..1 bar

    ctx.save();
    ctx.globalAlpha *= clamp01(alpha);
    ctx.font = "600 21px 'Noto Sans', 'DejaVu Sans', sans-serif";
    const subLines = subtitle ? wrapText(ctx, subtitle, w - 52) : [];

    // Compute collision-free vertical rhythm (auto-grow height if caller passed a compact h)
    const topPad = 32;
    const titleH = title ? 30 : 0;
    const valueH = value ? 62 : 0;
    const subH = subLines.length ? (subLines.length * 26 + 10) : 0;
    const barH = progress != null ? 28 : 0;
    const neededH = topPad + titleH + valueH + subH + barH + 22;
    const finalH = Math.max(h, neededH);

    const x = cx - w * 0.5;
    const y = cy - finalH * 0.5;

    ctx.fillStyle = "rgba(15,23,42,0.86)";
    ctx.strokeStyle = hexToRgba(accent, 0.72);
    ctx.lineWidth = 2.5;
    ctx.shadowColor = hexToRgba(accent, 0.30);
    ctx.shadowBlur = 24;
    roundRectPath(ctx, x, y, w, finalH, 22);
    ctx.fill();
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Top accent rim
    ctx.fillStyle = accent;
    roundRectPath(ctx, x + 24, y + 12, Math.min(96, w * 0.25), 5, 3);
    ctx.fill();

    ctx.textAlign = "center";
    ctx.textBaseline = "alphabetic";
    let curY = y + topPad;
    if (title) {
      curY += 16;
      ctx.fillStyle = "#94a3b8";
      ctx.font = "800 18px 'Noto Sans', 'DejaVu Sans', sans-serif";
      ctx.fillText(title.toUpperCase(), cx, curY);
      curY += 16;
    }
    if (value) {
      curY += 44;
      ctx.fillStyle = "#f8fafc";
      ctx.font = "900 46px 'Noto Sans', 'DejaVu Sans', sans-serif";
      ctx.fillText(value, cx, curY);
      curY += 16;
    }
    if (subLines.length) {
      curY += 22;
      ctx.fillStyle = "#cbd5e1";
      ctx.font = "600 20px 'Noto Sans', 'DejaVu Sans', sans-serif";
      for (let i = 0; i < subLines.length; i++) {
        ctx.fillText(subLines[i], cx, curY + i * 26);
      }
    }
    if (progress != null) {
      const pw = w - 56;
      const px = cx - pw * 0.5;
      const py = y + finalH - 24;
      ctx.fillStyle = "rgba(148,163,184,0.18)";
      roundRectPath(ctx, px, py, pw, 10, 5); ctx.fill();
      ctx.fillStyle = accent;
      roundRectPath(ctx, px, py, Math.max(10, pw * clamp01(progress)), 10, 5); ctx.fill();
    }
    ctx.restore();
  }

  function drawOpticalTarget(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#f43f5e";
    const accent2 = o.accent2 || "#38bdf8";
    const mode = o.mode || "fixation"; // fixation|rings|spiral|troxler

    ctx.save();
    ctx.translate(cx, cy);
    if (mode === "troxler") {
      // Soft colored fading aura circles around sharp center cross
      for (let i = 0; i < 8; i++) {
        const ang = (i / 8) * Math.PI * 2 + t * 0.15;
        const ox = Math.cos(ang) * r * 0.72;
        const oy = Math.sin(ang) * r * 0.72;
        const rg = ctx.createRadialGradient(ox, oy, 4, ox, oy, r * 0.36);
        rg.addColorStop(0, hexToRgba(i % 2 === 0 ? accent2 : "#a855f7", 0.55));
        rg.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = rg;
        ctx.beginPath(); ctx.arc(ox, oy, r * 0.36, 0, Math.PI * 2); ctx.fill();
      }
    } else if (mode === "spiral") {
      ctx.strokeStyle = accent2;
      ctx.lineWidth = 5;
      ctx.beginPath();
      for (let a = 0; a < Math.PI * 10; a += 0.12) {
        const rr = (a / (Math.PI * 10)) * r;
        const sx = Math.cos(a - t * 4.5) * rr;
        const sy = Math.sin(a - t * 4.5) * rr;
        if (a === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
      }
      ctx.stroke();
    } else {
      for (let k = 1; k <= 5; k++) {
        const rr = ((k / 5) * r + (t * 36) % (r / 5));
        ctx.strokeStyle = hexToRgba(accent2, clamp01(1 - rr / (r * 1.15)) * 0.55);
        ctx.lineWidth = 2.5;
        ctx.beginPath(); ctx.arc(0, 0, rr, 0, Math.PI * 2); ctx.stroke();
      }
    }
    // High-focus center dot/cross
    ctx.fillStyle = accent;
    ctx.shadowColor = accent;
    ctx.shadowBlur = 18;
    ctx.beginPath(); ctx.arc(0, 0, 10 + Math.sin(t * 6) * 1.8, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.moveTo(-18, 0); ctx.lineTo(18, 0); ctx.moveTo(0, -18); ctx.lineTo(0, 18); ctx.stroke();
    ctx.restore();
  }

  function drawClock(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#38bdf8";
    const progress = clamp01(o.progress == null ? ((t % 6) / 6) : o.progress);
    const label = o.label || "";

    ctx.save();
    ctx.translate(cx, cy);
    ctx.fillStyle = "rgba(11,17,32,0.85)";
    ctx.strokeStyle = "rgba(148,163,184,0.22)";
    ctx.lineWidth = 8;
    ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.fill(); ctx.stroke();

    // Glowing progress arc
    ctx.strokeStyle = accent;
    ctx.lineWidth = 8;
    ctx.lineCap = "round";
    ctx.shadowColor = accent;
    ctx.shadowBlur = 18;
    ctx.beginPath();
    ctx.arc(0, 0, r, -Math.PI * 0.5, -Math.PI * 0.5 + progress * Math.PI * 2);
    ctx.stroke();

    // Tick marks
    ctx.shadowBlur = 0;
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2;
      ctx.strokeStyle = i % 3 === 0 ? "#e2e8f0" : "rgba(148,163,184,0.35)";
      ctx.lineWidth = i % 3 === 0 ? 3 : 1.5;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * (r - 18), Math.sin(a) * (r - 18));
      ctx.lineTo(Math.cos(a) * (r - 8), Math.sin(a) * (r - 8));
      ctx.stroke();
    }

    if (label) {
      ctx.fillStyle = "#f8fafc";
      ctx.font = "900 42px 'Noto Sans', 'DejaVu Sans', sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(label, 0, 2);
    } else {
      const ang = -Math.PI * 0.5 + progress * Math.PI * 2;
      ctx.strokeStyle = "#f8fafc";
      ctx.lineWidth = 4;
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(ang) * (r * 0.62), Math.sin(ang) * (r * 0.62)); ctx.stroke();
    }
    ctx.restore();
  }

  function drawECG(ctx, x, y, w, h, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#f43f5e";
    const bpm = o.bpm || 82;
    const speed = bpm / 60;

    ctx.save();
    ctx.strokeStyle = accent;
    ctx.lineWidth = 4;
    ctx.shadowColor = accent;
    ctx.shadowBlur = 16;
    ctx.beginPath();
    for (let i = 0; i <= 140; i++) {
      const u = i / 140;
      const phase = ((u * 2.5 - t * speed) % 1 + 1) % 1;
      let amp = 0;
      if (phase > 0.10 && phase < 0.16) amp = 0.22 * Math.sin(((phase - 0.10) / 0.06) * Math.PI);
      else if (phase > 0.22 && phase < 0.25) amp = -0.25;
      else if (phase >= 0.25 && phase < 0.29) amp = 1.0 * Math.sin(((phase - 0.25) / 0.04) * Math.PI);
      else if (phase >= 0.29 && phase < 0.33) amp = -0.35 * Math.sin(((phase - 0.29) / 0.04) * Math.PI);
      else if (phase > 0.42 && phase < 0.55) amp = 0.28 * Math.sin(((phase - 0.42) / 0.13) * Math.PI);
      const px = x + u * w;
      const py = y + h * 0.5 - amp * h * 0.45;
      if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawNetwork(ctx, nodes, edges, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#38bdf8";
    const hot = o.hotColor || "#f43f5e";
    ctx.save();
    for (let i = 0; i < edges.length; i++) {
      const [a, b, isHot] = edges[i];
      const na = nodes[a], nb = nodes[b];
      if (!na || !nb) continue;
      ctx.strokeStyle = hexToRgba(isHot ? hot : accent, isHot ? 0.65 : 0.30);
      ctx.lineWidth = isHot ? 3.2 : 2;
      ctx.beginPath(); ctx.moveTo(na.x, na.y); ctx.lineTo(nb.x, nb.y); ctx.stroke();
      const p = (t * 0.9 + i * 0.21) % 1;
      ctx.fillStyle = isHot ? hot : accent;
      ctx.beginPath(); ctx.arc(lerp(na.x, nb.x, p), lerp(na.y, nb.y, p), 3.5, 0, Math.PI * 2); ctx.fill();
    }
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i];
      const col = n.color || accent;
      ctx.fillStyle = "#0b1120";
      ctx.strokeStyle = col;
      ctx.lineWidth = 3;
      ctx.shadowColor = col;
      ctx.shadowBlur = 14;
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r || 18, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      if (n.label) {
        ctx.shadowBlur = 0;
        ctx.fillStyle = "#f8fafc";
        ctx.font = "700 15px 'Noto Sans', 'DejaVu Sans', sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(n.label, n.x, n.y);
      }
    }
    ctx.restore();
  }

  function drawRipples(ctx, cx, cy, t, accent, count, maxR) {
    const n = count || 4;
    const mr = maxR || 190;
    ctx.save();
    for (let i = 0; i < n; i++) {
      const p = ((t * 0.65 + i / n) % 1);
      const rr = 22 + p * mr;
      ctx.strokeStyle = hexToRgba(accent || "#38bdf8", (1 - p) * 0.55);
      ctx.lineWidth = 2.5 * (1 - p * 0.5);
      ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2); ctx.stroke();
    }
    ctx.restore();
  }

  // ==========================================================================
  // 4. EDITORIAL HUD, TOP PILL, PROGRESS BAR & KINETIC KARAOKE CAPTIONS
  // ==========================================================================
  function wrapText(ctx, text, maxW) {
    const words = String(text || "").split(/\s+/).filter(Boolean);
    const lines = [];
    let cur = "";
    for (const w of words) {
      const test = cur ? `${cur} ${w}` : w;
      if (ctx.measureText(test).width > maxW && cur) {
        lines.push(cur);
        cur = w;
      } else {
        cur = test;
      }
    }
    if (cur) lines.push(cur);
    return lines.length ? lines : [""];
  }

  function drawTopBadge(ctx, text, accent, alpha) {
    const s = String(text || "").trim().toUpperCase();
    if (!s) return;
    ctx.save();
    ctx.globalAlpha *= clamp01(alpha == null ? 1 : alpha);
    ctx.font = "800 17px 'Noto Sans', 'DejaVu Sans', sans-serif";
    const tw = ctx.measureText(s).width;
    const pw = Math.min(W - 96, tw + 46);
    const px = (W - pw) * 0.5;
    const py = 74;

    ctx.fillStyle = "rgba(11,17,32,0.82)";
    ctx.strokeStyle = hexToRgba(accent || "#38bdf8", 0.72);
    ctx.lineWidth = 2;
    roundRectPath(ctx, px, py, pw, 38, 19);
    ctx.fill();
    ctx.stroke();

    // Glowing indicator dot
    ctx.fillStyle = accent || "#38bdf8";
    ctx.shadowColor = accent || "#38bdf8";
    ctx.shadowBlur = 10;
    ctx.beginPath(); ctx.arc(px + 18, py + 19, 4.5, 0, Math.PI * 2); ctx.fill();

    ctx.shadowBlur = 0;
    ctx.fillStyle = "#f1f5f9";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(s, px + 32, py + 20);
    ctx.restore();
  }

  function drawBigHeadline(ctx, text, cy, opts) {
    const o = opts || {};
    const accent = o.accent || "#38bdf8";
    const size = o.size || 52;
    const alpha = o.alpha == null ? 1 : o.alpha;
    const s = String(text || "").trim();
    if (!s) return;

    ctx.save();
    ctx.globalAlpha *= clamp01(alpha);
    ctx.font = `900 ${size}px 'Noto Sans', 'DejaVu Sans', sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const lines = wrapText(ctx, s, W - 96);
    const lh = size * 1.18;
    const topY = cy - ((lines.length - 1) * lh) * 0.5;

    for (let i = 0; i < lines.length; i++) {
      const ly = topY + i * lh;
      ctx.lineWidth = 10;
      ctx.lineJoin = "round";
      ctx.strokeStyle = "rgba(2,6,23,0.92)";
      ctx.strokeText(lines[i], W * 0.5, ly);
      ctx.fillStyle = i === lines.length - 1 && lines.length > 1 ? accent : "#f8fafc";
      ctx.shadowColor = hexToRgba(accent, 0.35);
      ctx.shadowBlur = 16;
      ctx.fillText(lines[i], W * 0.5, ly);
    }
    ctx.restore();
  }

  function drawProgressBar(ctx, t, duration, accent) {
    const p = clamp01(t / Math.max(0.1, duration));
    ctx.save();
    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.fillRect(0, 0, W, 6);
    ctx.fillStyle = accent || "#38bdf8";
    ctx.shadowColor = accent || "#38bdf8";
    ctx.shadowBlur = 10;
    ctx.fillRect(0, 0, W * p, 6);
    ctx.restore();
  }

  // Build rhythmic 2-3 word karaoke chunks once per episode (never crossing sentence breaks or pauses!)
  function buildCaptionChunks(words) {
    const chunks = [];
    let cur = [];
    for (let i = 0; i < words.length; i++) {
      const w = words[i];
      cur.push(w);
      const next = words[i + 1];
      const pauseAfter = next ? (Number(next.start) - Number(w.end)) > 0.22 : true;
      const endsPunct = Boolean(w.break_after) || /[.!?;:—–-]$/.test(w.word);
      const charLen = cur.reduce((a, x) => a + x.word.length + 1, 0);
      if (cur.length >= 3 || endsPunct || pauseAfter || charLen >= 20) {
        chunks.push({
          words: cur,
          start: cur[0].start,
          end: cur[cur.length - 1].end,
        });
        cur = [];
      }
    }
    if (cur.length) {
      chunks.push({ words: cur, start: cur[0].start, end: cur[cur.length - 1].end });
    }
    return chunks;
  }

  let _cachedChunks = null;
  let _cachedWordsRef = null;

  function drawKineticCaptions(ctx, words, t, opts) {
    if (!Array.isArray(words) || !words.length) return;
    if (_cachedWordsRef !== words) {
      _cachedWordsRef = words;
      _cachedChunks = buildCaptionChunks(words);
    }
    const chunks = _cachedChunks;
    let activeChunk = null;
    for (let i = 0; i < chunks.length; i++) {
      const c = chunks[i];
      const nextStart = i + 1 < chunks.length ? chunks[i + 1].start : c.end + 0.5;
      if (t >= c.start - 0.05 && t < nextStart - 0.03) {
        activeChunk = c;
        break;
      }
    }
    if (!activeChunk) return;

    const o = opts || {};
    const accent = o.accent || "#38bdf8";
    const hot = o.hotColor || "#facc15";
    const yCenter = o.y || 978; // Safe zone: above YT Shorts/IG Reels bottom overlays!
    const emphasisSet = new Set((o.emphasisWords || []).map((w) => String(w).toLowerCase().replace(/[^a-z0-9']/g, "")));

    const chunkAge = Math.max(0, t - activeChunk.start);
    const popScale = lerp(0.92, 1.0, easeOutBack(clamp01(chunkAge / 0.16)));

    ctx.save();
    ctx.translate(W * 0.5, yCenter);
    ctx.scale(popScale, popScale);
    ctx.font = "900 46px 'Noto Sans', 'DejaVu Sans', sans-serif";
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";

    // Measure chunk width to center cleanly (auto-shrink if wide)
    const gap = 14;
    let widths = activeChunk.words.map((w) => ctx.measureText(w.word.toUpperCase()).width);
    let totalW = widths.reduce((a, b) => a + b, 0) + gap * (activeChunk.words.length - 1);
    const maxAllowed = W - 92;
    let fontSize = 46;
    if (totalW > maxAllowed) {
      fontSize = Math.max(30, Math.floor(46 * (maxAllowed / totalW)));
      ctx.font = `900 ${fontSize}px 'Noto Sans', 'DejaVu Sans', sans-serif`;
      widths = activeChunk.words.map((w) => ctx.measureText(w.word.toUpperCase()).width);
      totalW = widths.reduce((a, b) => a + b, 0) + gap * (activeChunk.words.length - 1);
    }

    // Subtle dark glass pill backing behind caption for 100% mobile readability
    ctx.fillStyle = "rgba(3,7,18,0.58)";
    roundRectPath(ctx, -totalW * 0.5 - 24, -fontSize * 0.78, totalW + 48, fontSize * 1.56, 18);
    ctx.fill();

    let curX = -totalW * 0.5;
    for (let i = 0; i < activeChunk.words.length; i++) {
      const w = activeChunk.words[i];
      const upper = w.word.toUpperCase();
      const norm = upper.toLowerCase().replace(/[^a-z0-9']/g, "");
      const isSpokenNow = t >= w.start - 0.03 && t <= w.end + 0.08;
      const isPast = t > w.end + 0.08;
      const isEmph = emphasisSet.has(norm);

      ctx.save();
      const wx = curX + widths[i] * 0.5;
      ctx.translate(wx, 0);
      if (isSpokenNow) {
        const wAge = clamp01((t - w.start) / 0.12);
        const ws = 1.0 + Math.sin(wAge * Math.PI) * 0.09;
        ctx.scale(ws, ws);
      }
      ctx.textAlign = "center";
      ctx.lineWidth = 10;
      ctx.lineJoin = "round";
      ctx.strokeStyle = "rgba(2,6,23,0.95)";
      ctx.strokeText(upper, 0, 0);

      if (isSpokenNow) {
        const col = isEmph ? hot : accent;
        ctx.fillStyle = col;
        ctx.shadowColor = col;
        ctx.shadowBlur = 18;
      } else if (isPast) {
        ctx.fillStyle = isEmph ? hot : "#f8fafc";
        ctx.shadowBlur = 0;
      } else {
        ctx.fillStyle = "rgba(226,232,240,0.68)";
        ctx.shadowBlur = 0;
      }
      ctx.fillText(upper, 0, 0);
      ctx.restore();

      curX += widths[i] + gap;
    }
    ctx.restore();
  }

  // ==========================================================================
  // 5. CINEMAKIT v2 STORYTELLING PROPS (FACE SCAN, HEART, MASK, SPLIT, GAUGE, CLOUD)
  // ==========================================================================
  function drawFaceScan(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#38bdf8";
    const hot = o.hotColor || "#f43f5e";
    const smile = clamp(o.smile == null ? 0.5 : o.smile, -1, 1);
    const eyeTwitch = clamp01(o.eyeTwitch == null ? 0 : o.eyeTwitch);
    const scanLine = o.scanLine !== false;
    const targetEye = o.targetEye || ""; // "left"|"right"|""

    ctx.save();
    ctx.translate(cx, cy);

    // Stylized geometric head silhouette with subtle neon rim
    ctx.fillStyle = "rgba(11,17,32,0.90)";
    ctx.strokeStyle = hexToRgba(accent, 0.85);
    ctx.lineWidth = 3.2;
    ctx.shadowColor = hexToRgba(accent, 0.45);
    ctx.shadowBlur = 18;
    ctx.beginPath();
    ctx.moveTo(0, -r);
    ctx.bezierCurveTo(r * 0.82, -r * 0.95, r * 0.86, -r * 0.1, r * 0.72, r * 0.45);
    ctx.bezierCurveTo(r * 0.56, r * 0.88, r * 0.25, r * 1.04, 0, r * 1.04);
    ctx.bezierCurveTo(-r * 0.25, r * 1.04, -r * 0.56, r * 0.88, -r * 0.72, r * 0.45);
    ctx.bezierCurveTo(-r * 0.86, -r * 0.1, -r * 0.82, -r * 0.95, 0, -r);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Facial biometric mesh lines
    ctx.strokeStyle = hexToRgba(accent, 0.18);
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(0, -r * 0.82); ctx.lineTo(0, r * 0.86);
    ctx.moveTo(-r * 0.65, -r * 0.12); ctx.lineTo(r * 0.65, -r * 0.12);
    ctx.moveTo(-r * 0.52, r * 0.36); ctx.lineTo(r * 0.52, r * 0.36);
    ctx.stroke();

    // Eyes with optional subtle micro-twitch on lower eyelid
    const ex = r * 0.31, ey = -r * 0.12;
    const blink = Math.sin(t * 1.1) > 0.97 ? 0.15 : 1.0;
    for (const side of [-1, 1]) {
      const isTarget = (side === -1 && targetEye === "left") || (side === 1 && targetEye === "right");
      const twitchOff = (isTarget || eyeTwitch > 0) ? Math.sin(t * 28) * 3.5 * eyeTwitch : 0;
      ctx.save();
      ctx.translate(side * ex, ey);
      ctx.strokeStyle = isTarget ? hot : accent;
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(-r * 0.17, 0);
      ctx.quadraticCurveTo(0, -r * 0.13 * blink, r * 0.17, 0);
      ctx.quadraticCurveTo(0, r * 0.11 * blink + twitchOff, -r * 0.17, 0);
      ctx.stroke();

      ctx.fillStyle = isTarget ? hot : accent;
      ctx.shadowColor = isTarget ? hot : accent;
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.arc(Math.sin(t * 1.3) * 3, 0, r * 0.055, 0, Math.PI * 2);
      ctx.fill();

      if (isTarget) {
        ctx.shadowBlur = 0;
        ctx.strokeStyle = hot;
        ctx.lineWidth = 2.4;
        const rr = r * 0.24 + Math.sin(t * 7) * 3;
        ctx.setLineDash([7, 5]);
        ctx.beginPath(); ctx.arc(0, 0, rr, 0, Math.PI * 2); ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.restore();
    }

    // Expressive mouth curve (smile > 0 upward, < 0 tense/down)
    ctx.strokeStyle = hexToRgba("#f8fafc", 0.9);
    ctx.lineWidth = 3.5;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(-r * 0.28, r * 0.42);
    ctx.quadraticCurveTo(0, r * 0.42 + smile * r * 0.22, r * 0.28, r * 0.42);
    ctx.stroke();

    // Sweeping horizontal biometric laser scan line
    if (scanLine) {
      const sy = -r * 0.9 + ((t * 0.55) % 1) * (r * 1.85);
      const sg = ctx.createLinearGradient(-r * 0.9, sy, r * 0.9, sy);
      sg.addColorStop(0, "rgba(0,0,0,0)");
      sg.addColorStop(0.5, hexToRgba(hot, 0.85));
      sg.addColorStop(1, "rgba(0,0,0,0)");
      ctx.strokeStyle = sg;
      ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(-r * 0.88, sy); ctx.lineTo(r * 0.88, sy); ctx.stroke();
    }
    ctx.restore();
  }

  function drawHeart(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#f43f5e";
    const cracked = clamp01(o.cracked == null ? 0 : o.cracked);
    const shield = clamp01(o.shield == null ? 0 : o.shield);
    const beat = 1 + Math.pow(Math.max(0, Math.sin(t * 3.8)), 6) * 0.08;

    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(beat, beat);

    const rg = ctx.createRadialGradient(0, 0, r * 0.15, 0, 0, r * 1.6);
    rg.addColorStop(0, hexToRgba(accent, 0.30));
    rg.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = rg;
    ctx.beginPath(); ctx.arc(0, 0, r * 1.6, 0, Math.PI * 2); ctx.fill();

    ctx.fillStyle = "rgba(15,23,42,0.9)";
    ctx.strokeStyle = accent;
    ctx.lineWidth = 4;
    ctx.shadowColor = accent;
    ctx.shadowBlur = 22;
    ctx.beginPath();
    ctx.moveTo(0, r * 0.82);
    ctx.bezierCurveTo(-r * 1.15, r * 0.15, -r * 1.12, -r * 0.88, 0, -r * 0.32);
    ctx.bezierCurveTo(r * 1.12, -r * 0.88, r * 1.15, r * 0.15, 0, r * 0.82);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    if (cracked > 0.02) {
      ctx.shadowBlur = 14;
      ctx.strokeStyle = "#facc15";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.moveTo(0, -r * 0.32);
      ctx.lineTo(-r * 0.16 * cracked, r * 0.02);
      ctx.lineTo(r * 0.14 * cracked, r * 0.24);
      ctx.lineTo(-r * 0.08 * cracked, r * 0.56 * cracked + r * 0.2);
      ctx.stroke();
    }

    if (shield > 0.02) {
      ctx.shadowBlur = 16;
      ctx.strokeStyle = hexToRgba("#38bdf8", shield * 0.85);
      ctx.lineWidth = 3.5;
      ctx.setLineDash([12, 7]);
      ctx.beginPath(); ctx.arc(0, 0, r * 1.18, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.restore();
  }

  function drawMask(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#38bdf8";
    const hot = o.hotColor || "#f43f5e";
    const split = clamp01(o.split == null ? 0.25 : o.split); // 0 = unified mask, 1 = mask pulls apart revealing shadow

    ctx.save();
    ctx.translate(cx, cy);

    // Hidden dark shadow core behind mask
    if (split > 0.05) {
      ctx.fillStyle = hexToRgba(hot, 0.22 * split);
      ctx.beginPath(); ctx.arc(0, 0, r * 0.88, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = hot;
      ctx.shadowColor = hot;
      ctx.shadowBlur = 18;
      ctx.beginPath();
      ctx.arc(-r * 0.24, -r * 0.08, r * 0.075, 0, Math.PI * 2);
      ctx.arc(r * 0.24, -r * 0.08, r * 0.075, 0, Math.PI * 2);
      ctx.fill();
    }

    // Left and right mask halves separating smoothly
    const dx = split * r * 0.52;
    const rot = split * 0.18;
    for (const side of [-1, 1]) {
      ctx.save();
      ctx.translate(side * dx, Math.sin(t * 2) * 3);
      ctx.rotate(side * rot);
      ctx.fillStyle = "rgba(15,23,42,0.94)";
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3.4;
      ctx.shadowColor = accent;
      ctx.shadowBlur = 16;
      ctx.beginPath();
      ctx.moveTo(0, -r * 0.92);
      ctx.bezierCurveTo(side * r * 0.88, -r * 0.86, side * r * 0.92, r * 0.35, 0, r * 0.92);
      ctx.lineTo(0, -r * 0.92);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Mask eye slit
      ctx.shadowBlur = 0;
      ctx.fillStyle = "#020617";
      ctx.strokeStyle = hexToRgba(accent, 0.7);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.ellipse(side * r * 0.32, -r * 0.12, r * 0.16, r * 0.075, side * -0.15, 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }

  function drawSplitCompare(ctx, cx, cy, w, h, opts) {
    const o = opts || {};
    const leftTitle = String(o.leftTitle || "SURFACE").toUpperCase();
    const rightTitle = String(o.rightTitle || "REALITY").toUpperCase();
    const leftBody = String(o.leftBody || o.leftSub || o.leftText || "");
    const rightBody = String(o.rightBody || o.rightSub || o.rightText || "");
    const leftColor = o.leftColor || "#38bdf8";
    const rightColor = o.rightColor || "#f43f5e";
    const reveal = clamp01(o.reveal == null ? 1 : o.reveal);

    const gap = 16;
    const colW = (w - gap) * 0.5;
    const x0 = cx - w * 0.5;
    const y0 = cy - h * 0.5;

    ctx.save();
    const cols = [
      { x: x0, title: leftTitle, body: leftBody, col: leftColor, a: 1 },
      { x: x0 + colW + gap, title: rightTitle, body: rightBody, col: rightColor, a: reveal },
    ];
    for (const c of cols) {
      ctx.save();
      ctx.globalAlpha *= c.a;
      ctx.fillStyle = "rgba(15,23,42,0.88)";
      ctx.strokeStyle = hexToRgba(c.col, 0.75);
      ctx.lineWidth = 2.6;
      ctx.shadowColor = hexToRgba(c.col, 0.28);
      ctx.shadowBlur = 18;
      roundRectPath(ctx, c.x, y0, colW, h, 20);
      ctx.fill(); ctx.stroke();
      ctx.shadowBlur = 0;

      ctx.fillStyle = c.col;
      roundRectPath(ctx, c.x + 20, y0 + 14, colW - 40, 5, 3);
      ctx.fill();

      ctx.textAlign = "center";
      ctx.fillStyle = c.col;
      ctx.font = "900 20px 'Noto Sans', 'DejaVu Sans', sans-serif";
      ctx.fillText(c.title, c.x + colW * 0.5, y0 + 50);

      ctx.fillStyle = "#f1f5f9";
      ctx.font = "700 21px 'Noto Sans', 'DejaVu Sans', sans-serif";
      const lines = wrapText(ctx, c.body, colW - 34);
      const startY = y0 + h * 0.56 - ((lines.length - 1) * 28) * 0.5;
      for (let i = 0; i < lines.length; i++) {
        ctx.fillText(lines[i], c.x + colW * 0.5, startY + i * 28);
      }
      ctx.restore();
    }
    ctx.restore();
  }

  function drawStatGauge(ctx, cx, cy, r, opts) {
    const o = opts || {};
    const accent = o.accent || "#38bdf8";
    const numVal = typeof o.value === "number" ? o.value : null;
    const maxVal = Number(o.max || 100) || 100;
    const progress = clamp01(o.progress != null ? o.progress : (numVal != null ? numVal / maxVal : 0.75));
    const suffix = o.suffix != null ? String(o.suffix) : "";
    const valueText = o.value != null ? `${o.value}${suffix}` : `${Math.round(progress * 100)}%`;
    const label = String(o.label || "").toUpperCase();

    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = "rgba(148,163,184,0.18)";
    ctx.lineWidth = 14;
    ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.stroke();

    ctx.strokeStyle = accent;
    ctx.lineWidth = 14;
    ctx.lineCap = "round";
    ctx.shadowColor = accent;
    ctx.shadowBlur = 20;
    ctx.beginPath();
    ctx.arc(0, 0, r, -Math.PI * 0.5, -Math.PI * 0.5 + progress * Math.PI * 2);
    ctx.stroke();

    ctx.shadowBlur = 0;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#f8fafc";
    ctx.font = "900 46px 'Noto Sans', 'DejaVu Sans', sans-serif";
    ctx.fillText(valueText, 0, label ? -10 : 2);
    if (label) {
      ctx.fillStyle = "#94a3b8";
      ctx.font = "800 17px 'Noto Sans', 'DejaVu Sans', sans-serif";
      ctx.fillText(label, 0, 28);
    }
    ctx.restore();
  }

  function drawThoughtCloud(ctx, cx, cy, w, h, opts) {
    const o = opts || {};
    const t = o.t || 0;
    const accent = o.accent || "#a855f7";
    const text = String(o.text || "");
    const bob = Math.sin(t * 2.2) * 5;

    ctx.save();
    ctx.translate(cx, cy + bob);
    ctx.fillStyle = "rgba(15,23,42,0.88)";
    ctx.strokeStyle = hexToRgba(accent, 0.8);
    ctx.lineWidth = 2.8;
    ctx.shadowColor = hexToRgba(accent, 0.35);
    ctx.shadowBlur = 20;
    roundRectPath(ctx, -w * 0.5, -h * 0.5, w, h, h * 0.42);
    ctx.fill(); ctx.stroke();

    // Thought trail bubbles below cloud
    ctx.shadowBlur = 0;
    ctx.beginPath(); ctx.arc(-w * 0.16, h * 0.64, 11, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.beginPath(); ctx.arc(-w * 0.25, h * 0.82, 6.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();

    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 23px 'Noto Sans', 'DejaVu Sans', sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const lines = wrapText(ctx, text, w - 52);
    const topY = -((lines.length - 1) * 28) * 0.5;
    for (let i = 0; i < lines.length; i++) {
      ctx.fillText(lines[i], 0, topY + i * 28);
    }
    ctx.restore();
  }

  // Wrap every draw* helper in defensive ctx.save()/ctx.restore() so AI scenes never leak canvas state!
  function safeWrap(fn) {
    return function (ctx) {
      if (ctx && typeof ctx.save === "function") {
        ctx.save();
        try {
          return fn.apply(null, arguments);
        } finally {
          ctx.restore();
        }
      }
      return fn.apply(null, arguments);
    };
  }

  window.CinemaKit = {
    W, H,
    clamp, clamp01, lerp,
    easeOutCubic, easeInOutCubic, easeOutBack, spring,
    hexToRgba, mixHex, roundRectPath, wrapText,
    drawBackdrop: safeWrap(drawBackdrop),
    drawVignette: safeWrap(drawVignette),
    withCamera,
    drawPerson: safeWrap(drawPerson),
    drawBrain: safeWrap(drawBrain),
    drawEye: safeWrap(drawEye),
    drawPhoneChat: safeWrap(drawPhoneChat),
    drawCard: safeWrap(drawCard),
    drawOpticalTarget: safeWrap(drawOpticalTarget),
    drawClock: safeWrap(drawClock),
    drawECG: safeWrap(drawECG),
    drawNetwork: safeWrap(drawNetwork),
    drawRipples: safeWrap(drawRipples),
    drawFaceScan: safeWrap(drawFaceScan),
    drawHeart: safeWrap(drawHeart),
    drawMask: safeWrap(drawMask),
    drawSplitCompare: safeWrap(drawSplitCompare),
    drawStatGauge: safeWrap(drawStatGauge),
    drawThoughtCloud: safeWrap(drawThoughtCloud),
    drawTopBadge: safeWrap(drawTopBadge),
    drawBigHeadline: safeWrap(drawBigHeadline),
    drawProgressBar: safeWrap(drawProgressBar),
    drawKineticCaptions: safeWrap(drawKineticCaptions),
  };
})();

