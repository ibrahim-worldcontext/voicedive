(() => {
  const $ = (id) => document.getElementById(id);
  const cloud = $('cloud'), tag = $('tag'), label = $('label');

  // ---------------- state ----------------
  const S = { state: 'connecting', muted: false, user: 0, ai: 0, uS: 0, aS: 0, t: 0, spin: 0 };
  const WORD = { connecting: 'Connecting', listening: 'Listening', speaking: 'Speaking',
                 working: 'Working', error: 'Reconnecting', muted: 'Muted' };
  // cloud palettes: [highlight, body, rim, glow]
  const PAL = {
    listening:  ['#f2fbff', '#9fd8ff', '#3d8bff', '#5aa9ff'],
    speaking:   ['#f5fcff', '#a9e0ff', '#3f86ff', '#7cc4ff'],
    working:    ['#f2fbff', '#9fd8ff', '#3d8bff', '#5aa9ff'],
    connecting: ['#e9eef7', '#b7c6dc', '#7d8fae', '#8ea3c4'],
    error:      ['#fff1f2', '#ffb3bb', '#e2525f', '#ff7d89'],
    muted:      ['#eceef2', '#b9bec8', '#7d8391', '#8b919c'],
  };
  const vstate = () => (S.muted ? 'muted' : S.state);

  // ---------------- tag text ----------------
  let caption = null, captionUntil = 0;
  const esc = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  function setLabel(html) {
    if (label.innerHTML === html) return;
    label.innerHTML = html;
  }
  function renderTag() {
    if (caption && performance.now() < captionUntil) return setLabel(caption);
    caption = null;
    setLabel(esc(WORD[vstate()] || 'Listening'));
  }
  function show(html, ms) { caption = html; captionUntil = performance.now() + ms; renderTag(); }
  setInterval(renderTag, 250);

  // ---------------- cloud ----------------
  const SIZE = 92, C = SIZE / 2, DPR = devicePixelRatio || 1;
  const ctx = cloud.getContext('2d');
  cloud.width = cloud.height = SIZE * DPR; ctx.scale(DPR, DPR);
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
  const rgba = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
  let pal = PAL.connecting.map(hex);

  function cloudPath(R, petals, bump, rot) {
    // a centre disc plus a ring of overlapping discs = soft scalloped cloud/flower
    ctx.beginPath();
    ctx.arc(C, C, R * 0.78, 0, Math.PI * 2);
    for (let i = 0; i < petals; i++) {
      const a = rot + (i / petals) * Math.PI * 2;
      const b = bump[i];
      const pr = R * (0.42 + b * 0.06);
      const d = R * (0.56 + b * 0.05);
      ctx.moveTo(C + Math.cos(a) * d + pr, C + Math.sin(a) * d);
      ctx.arc(C + Math.cos(a) * d, C + Math.sin(a) * d, pr, 0, Math.PI * 2);
    }
  }

  const CLOUD_R = 25, PETALS = 7, ROT = -Math.PI / 2, ZERO = new Array(7).fill(0);
  const waves = [];
  let waveT = 0;

  function frame() {
    S.t += 1 / 60;
    S.uS += (S.user - S.uS) * 0.25;
    S.aS += (S.ai - S.aS) * 0.25;
    const v = vstate();
    pal = pal.map((c, i) => mix(c, hex(PAL[v][i]), 0.07));
    const lvl = v === 'speaking' ? Math.min(1, S.aS * 9) : v === 'muted' ? 0 : Math.min(1, S.uS * 10);
    S.spin += v === 'working' ? 0.045 : v === 'connecting' ? 0.012 : 0.004 + lvl * 0.01;

    if (lvl > 0.15 && S.t - waveT > 0.28) { waves.push({ r: 0.15, k: Math.min(1, lvl * 1.4) }); waveT = S.t; }
    for (let i = waves.length - 1; i >= 0; i--) { waves[i].r += 0.018; if (waves[i].r >= 1) waves.splice(i, 1); }
    const R = CLOUD_R + 1.5;   // drawn a touch larger than the window shape, so edges are clean
    const petals = PETALS;
    const bump = ZERO;

    ctx.clearRect(0, 0, SIZE, SIZE);

    // glassy body
    cloudPath(R, petals, bump, ROT);
    const hx = C - R * 0.35 + Math.cos(S.spin) * 4, hy = C - R * 0.45 + Math.sin(S.spin) * 3;
    const g = ctx.createRadialGradient(hx, hy, R * 0.05, C, C, R * (1.2 - lvl * 0.25));
    g.addColorStop(0, rgba(pal[0]));
    g.addColorStop(0.38, rgba(pal[1]));
    g.addColorStop(1, rgba(pal[2]));
    ctx.fillStyle = g;
    ctx.fill('nonzero');

    // inner rim light
    ctx.save();
    cloudPath(R, petals, bump, ROT);
    ctx.clip('nonzero');
    const rim = ctx.createRadialGradient(C, C, R * 0.7, C, C, R * 1.25);
    rim.addColorStop(0, 'rgba(255,255,255,0)');
    rim.addColorStop(1, `rgba(255,255,255,${0.3 + lvl * 0.35})`);
    ctx.fillStyle = rim; ctx.fillRect(0, 0, SIZE, SIZE);
    // voice ripples spreading from the centre
    for (const w of waves) {
      const r = w.r * R * 1.3, a = (1 - w.r) * 0.45 * w.k;
      ctx.strokeStyle = `rgba(255,255,255,${a})`; ctx.lineWidth = 2.2;
      ctx.beginPath(); ctx.arc(C, C, r, 0, Math.PI * 2); ctx.stroke();
    }
    // working: a bright arc orbiting inside the cloud
    if (v === 'working' || v === 'connecting') {
      ctx.strokeStyle = 'rgba(255,255,255,.75)'; ctx.lineWidth = 2.5; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.arc(C, C, R * 0.98, S.spin * 3, S.spin * 3 + 1.2); ctx.stroke();
    }
    ctx.restore();

    // pointer glyph (tilts with activity)
    ctx.save();
    ctx.translate(C, C + 1);
    ctx.rotate(-0.35 + Math.sin(S.t * 1.4) * 0.06 + (v === 'working' ? Math.sin(S.t * 6) * 0.12 : 0));
    const s = 9.5 + lvl * 1.2;
    ctx.beginPath();
    ctx.moveTo(-s * 0.55, -s * 0.8);
    ctx.lineTo(s * 0.95, 0);
    ctx.lineTo(-s * 0.55, s * 0.8);
    ctx.quadraticCurveTo(-s * 0.25, 0, -s * 0.55, -s * 0.8);
    ctx.closePath();
    ctx.lineJoin = 'round'; ctx.lineWidth = 3;
    const ink = v === 'muted' ? '#3b404b' : v === 'error' ? '#5c1520' : '#163566';
    ctx.strokeStyle = ink; ctx.fillStyle = ink;
    ctx.globalAlpha = v === 'muted' ? 0.55 : 0.92;
    ctx.fill(); ctx.stroke();
    ctx.restore();

    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  // ---------------- events from Python ----------------
  let liveYou = '';
  function handle(ev, d) {
    switch (ev) {
      case 'levels': S.user = d.user || 0; S.ai = d.ai || 0; break;
      case 'state': S.state = d.value; break;
      case 'you':
        liveYou = d.text;
        show(`<span class="q">${esc(d.text)}</span>`, d.final ? 4500 : 2500);
        break;
      case 'action':
        if (d.status === 'running') show(`<span class="dim">${esc(d.summary)}…</span>`, 8000);
        else show(`<span class="${d.status === 'ok' ? 'ok' : 'bad'}">${d.status === 'ok' ? '✓' : '✕'}</span> ${esc(d.summary)}`, 4500);
        break;
      case 'toast': show(`<span class="dim">${esc(d.text)}</span>`, 3500); break;
      case 'error': S.state = 'error'; show(`<span class="bad">${esc(d.text)}</span>`, 15000); break;
      case 'muted': S.muted = d.value; caption = null; break;
    }
    renderTag();
  }
  window.vd = { batch: (list) => list.forEach(([e, d]) => handle(e, d)) };

  // ---------------- controls ----------------
  const api = () => window.pywebview && window.pywebview.api;
  let downAt = 0, downX = 0, downY = 0;
  cloud.addEventListener('mousedown', (e) => { downAt = Date.now(); downX = e.screenX; downY = e.screenY; });
  cloud.addEventListener('mouseup', (e) => {   // click (not drag) toggles mute
    if (Date.now() - downAt < 350 && Math.abs(e.screenX - downX) + Math.abs(e.screenY - downY) < 5)
      api() && api().toggle_mute();
  });
  $('close').onclick = () => api() && api().quit();

  // Only the cloud and the tag are part of the window; the rest is see-through.
  let shapeKey = '';
  function reshape() {
    if (!api()) return;
    const k = devicePixelRatio || 1, rects = [];
    const box = (el, r) => {
      const b = el.getBoundingClientRect();
      rects.push([b.left * k, b.top * k, b.width * k, b.height * k, r * k]);
    };
    const cb = cloud.getBoundingClientRect();
    const disc = (cx, cy, r) => rects.push([(cb.left + cx - r) * k, (cb.top + cy - r) * k, 2 * r * k, 2 * r * k, r * k]);
    disc(C, C, CLOUD_R * 0.78);
    for (let i = 0; i < PETALS; i++) {
      const a = ROT + (i / PETALS) * Math.PI * 2;
      disc(C + Math.cos(a) * CLOUD_R * 0.56, C + Math.sin(a) * CLOUD_R * 0.56, CLOUD_R * 0.42);
    }
    box(tag, 14);
    const key = JSON.stringify(rects.map((r) => r.map(Math.round)));
    if (key !== shapeKey) { shapeKey = key; api().set_shape(rects); }
  }
  new ResizeObserver(() => requestAnimationFrame(reshape)).observe(tag);
  new MutationObserver(() => requestAnimationFrame(reshape)).observe(label, { childList: true, subtree: true, characterData: true });
  window.addEventListener('pywebviewready', reshape);
  setInterval(reshape, 500);
  renderTag();
})();
