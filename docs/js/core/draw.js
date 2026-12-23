/* Pi Motion Cam web — overlay drawing and the touch editor (tap a zone, drag a box). */
'use strict';
const SDraw = (() => {
  const { $, S } = SC, RED = '#ff3b30', GREEN = '#34d058', AMBER = '#ffb000', BLUE = '#58a6ff';
  const fs = () => Math.max(13, S.W / 46);
  function tag(c, text, x, y, bg, fg = '#000', size = fs()) {   // label on a coloured plate, kept inside the picture
    c.font = `600 ${size}px system-ui`; const w = c.measureText(text).width + 10, h = size + 7; x = Math.min(Math.max(0, x), c.canvas.width - w); y = Math.min(Math.max(0, y), c.canvas.height - h);
    c.fillStyle = bg; c.fillRect(x, y, w, h); c.fillStyle = fg; c.fillText(text, x + 5, y + size + 1); return h;
  }
  function box(c, [x, y, w, h], color, text, { thick = 1, dash = false } = {}) {
    c.save(); c.lineWidth = Math.max(2, S.W / 320) * thick; c.strokeStyle = color; if (dash) c.setLineDash([8, 5]); c.strokeRect(x, y, w, h); c.restore();
    if (text) tag(c, text, x - 1, y - fs() - 7 < 0 ? y : y - fs() - 7, color, color === RED ? '#fff' : '#000');
  }
  function zone(c, z, color, text) {
    if (z.full) return; const p = SC.geo.toPx(z.points); c.save(); c.beginPath(); p.forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y)); c.closePath();
    c.globalAlpha = 0.12; c.fillStyle = color; c.fill(); c.globalAlpha = 1; c.lineWidth = Math.max(2, S.W / 280); c.strokeStyle = color; c.stroke(); c.restore();
    const top = p.reduce((a, b) => b[1] < a[1] ? b : a); tag(c, text || z.name, top[0], top[1] + 3, color);
  }
  const BONES = [[5, 7], [7, 9], [6, 8], [8, 10], [5, 6], [5, 11], [6, 12], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16]];
  function skeleton(c, kp) { c.save(); c.strokeStyle = '#c792ea'; c.lineWidth = Math.max(2, S.W / 360); for (const [a, b] of BONES) if (kp[a].s > 0.3 && kp[b].s > 0.3) { c.beginPath(); c.moveTo(kp[a].x, kp[a].y); c.lineTo(kp[b].x, kp[b].y); c.stroke(); } c.restore(); }

  function paint() {
    const c = S.octx; c.clearRect(0, 0, S.W, S.H);
    if (S.running || S.held) { try { SC.active().draw(c); } catch (e) { console.error('draw', e); } }
    if (S.edit) paintEdit(c);
  }
  function paintEdit(c) {
    const e = S.edit, p = SC.geo.toPx(e.pts); c.save(); c.strokeStyle = '#fff'; c.lineWidth = Math.max(3, S.W / 240); c.setLineDash([10, 6]);
    if (e.kind === 'box') { if (p.length === 2) c.strokeRect(Math.min(p[0][0], p[1][0]), Math.min(p[0][1], p[1][1]), Math.abs(p[1][0] - p[0][0]), Math.abs(p[1][1] - p[0][1])); }
    else { c.beginPath(); p.forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y)); if (p.length > 2) c.closePath(); c.stroke(); c.setLineDash([]); p.forEach(([x, y], i) => { c.beginPath(); c.arc(x, y, Math.max(8, S.W / 70), 0, 7); c.fillStyle = i ? '#fff' : GREEN; c.fill(); }); }
    c.restore();
  }

  // ---------- editor: the picture is frozen while drawing, so the shape lands where the finger is ----------
  function edit(kind, done) {
    if (!S.running && !S.held) return SC.toast('Start the camera, a video or a stream first', 'warning');
    finish(false); S.edit = { kind, pts: [], done, paused: false }; const v = S.video;
    if (v.pause && !v.paused && !v.ended) { v.pause(); S.edit.paused = true; }
    $('stage').classList.add('editing'); $('editBar').hidden = false; $('editUndo').hidden = $('editDone').hidden = kind === 'box';
    $('editMsg').textContent = kind === 'box' ? 'Drag a box around the item with your finger.' : 'Tap the corners of the zone. Tap the green dot or Done to close it.';
    $('stage').scrollIntoView({ block: 'start' }); paint();
  }
  function finish(ok) {
    const e = S.edit; if (!e) return; const r = v => +v.toFixed(4), pts = e.pts.map(p => p.map(r));
    if (ok && e.kind === 'zone' && pts.length < 3) return SC.toast('A zone needs at least 3 corners', 'warning');
    let val = null;
    if (ok && e.kind === 'zone') val = pts;
    if (ok && e.kind === 'box') { const [a, b] = pts, w = Math.abs(b[0] - a[0]) * S.W, h = Math.abs(b[1] - a[1]) * S.H; if (w < 6 || h < 6) { e.pts = []; return SC.toast('Drag a little further to make a box', 'warning'); } val = [Math.min(a[0], b[0]) * S.W, Math.min(a[1], b[1]) * S.H, w, h]; }
    S.edit = null; $('stage').classList.remove('editing'); $('editBar').hidden = true;
    if (val) e.done(val); if (e.paused) S.video.play().catch(() => { }); paint();
  }
  const at = ev => { const r = S.overlay.getBoundingClientRect(); return [Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height))]; };
  function init() {
    const o = S.overlay;
    o.addEventListener('pointerdown', ev => {
      const e = S.edit; if (!e) return; ev.preventDefault(); const p = at(ev), r = o.getBoundingClientRect();
      if (e.kind === 'box') { o.setPointerCapture?.(ev.pointerId); e.pts = [p, p]; e.drag = true; return paint(); }
      if (e.pts.length >= 3 && Math.hypot((p[0] - e.pts[0][0]) * r.width, (p[1] - e.pts[0][1]) * r.height) < 26) return finish(true);
      e.pts.push(p); paint();
    });
    o.addEventListener('pointermove', ev => { const e = S.edit; if (e?.drag) { ev.preventDefault(); e.pts[1] = at(ev); paint(); } });
    const up = () => { const e = S.edit; if (e?.drag) { e.drag = false; finish(true); } }; o.addEventListener('pointerup', up); o.addEventListener('pointercancel', up);
    $('editDone').onclick = () => finish(true); $('editCancel').onclick = () => finish(false); $('editUndo').onclick = () => { S.edit?.pts.pop(); paint(); };
  }
  return { init, paint, edit, finish, box, zone, tag, skeleton, fs, RED, GREEN, AMBER, BLUE };
})();
