/* Pi Motion Cam web — shared module glue for "lock the scene and watch it": used by Locked state (modules/locked.js) and the
 * Farm monitor's Equipment watch (modules/equipment.js). Detection logic: js/lockwatch.js (named COCO objects) and
 * js/lockanon.js (small / unnamed regions locked as Obj 1, Obj 2, …). */
'use strict';
const SLockUI = (() => {
  const STRICT = { high: 0.2, medium: 0.35, low: 0.6 };   // centre may shift this many object-sizes before it counts as "moved"
  const ANON_THR = { high: 0.8, medium: 0.65, low: 0.5 }; // NCC threshold (higher = more sensitive to a change)
  const LABEL = { locked: '🔒 locked', moved: '↔️ moved', missing: '❓ missing', added: '➕ new object' };

  function grabGray(maxW = 640) {                         // grayscale snapshot of the current video frame (file or camera)
    const v = SC.S.video; if (!v) return null;
    const vw = v.videoWidth || v.width || SC.S.W, vh = v.videoHeight || v.height || SC.S.H; if (!vw) return null;
    const sc = Math.min(1, maxW / vw), W = Math.max(1, Math.round(vw * sc)), H = Math.max(1, Math.round(vh * sc));
    const c = grabGray.c ||= document.createElement('canvas');
    const x = grabGray.x ||= c.getContext('2d', { willReadFrequently: true });
    if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
    try { x.drawImage(v, 0, 0, W, H); } catch { return null; }
    const d = x.getImageData(0, 0, W, H).data, g = new Uint8Array(W * H);
    for (let i = 0; i < W * H; i++) g[i] = (d[i * 4] * 77 + d[i * 4 + 1] * 150 + d[i * 4 + 2] * 29) >> 8;
    return { data: g, W, H, scaleX: SC.S.W / W, scaleY: SC.S.H / H };
  }

  function make(spec) {
    const m = SC.register({
      id: spec.id, name: spec.name, icon: spec.icon, desc: spec.desc, schedule: true,
      defaults: Object.assign({ autoLock: true, strict: 'medium', intervalSec: 10, schedule: '', cooldown: 30, ...(spec.anon ? { anon: true } : {}) }, spec.defaults || {}),
      fields: [
        { k: 'autoLock', label: '🔒 Lock automatically when the camera / video starts', type: 'check' },
        { k: 'strict', label: 'Strictness', type: 'select', options: [['high', 'High — tiny shifts count'], ['medium', 'Medium (recommended)'], ['low', 'Low — only clear moves']] },
        { k: 'intervalSec', label: 'Compare every (s)', type: 'range', min: 3, max: 60, step: 1 },
        ...(spec.anon ? [{ k: 'anon', label: 'Also lock small / unnamed objects (Obj 1, Obj 2, …)', type: 'check' }] : []),
        ...(spec.fields || []),
      ],
      typeLabel: t => LABEL[t] || t,
      engine: null, anon: null, anonSize: null, flagged: new Map(), srcKey: null, lastTick: 0, lastResult: null, manualOff: false, lockedAt: 0,
      opts() { const c = this.cfg; return { tol: STRICT[c.strict] ?? 0.35, intervalMs: c.intervalSec * 1000, alertNew: spec.alertNew, classes: spec.classes ? (c.classes || spec.classes) : null, lockPeople: false }; },
      anonOpts() { const c = this.cfg; return { thr: ANON_THR[c.strict] ?? 0.65, moveTol: STRICT[c.strict] ?? 0.35 }; },
      lock(now) { this.engine = SLock.create(this.opts()); this.engine.arm(now ?? performance.now()); this.anon = (spec.anon && typeof SLockAnon !== 'undefined') ? SLockAnon.create(this.anonOpts()) : null; this.anonSize = null; this.flagged.clear(); this.manualOff = false; this.lastResult = null; this.refresh(); },
      unlock() { this.engine?.disarm(); this.anon?.disarm(); this.manualOff = true; this.flagged.clear(); this.refresh(); },
      onEnable() { this.srcKey = null; this.manualOff = false; },
      reset() { this.flagged.clear(); },
      anonBoxes() { const g = this.anonSize, list = this.anon?.objects || []; if (!g) return list; return list.map(o => ({ ...o, box: [o.box[0] * g.scaleX, o.box[1] * g.scaleY, o.box[2] * g.scaleX, o.box[3] * g.scaleY] })); },
      allLocked() { return [...(this.engine?.baseline || []), ...this.anonBoxes()]; },
      onDetect(F) {
        if (F.detOff || !this.active()) return;
        const key = SC.S.source + '|' + SC.S.W + 'x' + SC.S.H;
        if (key !== this.srcKey || F.now - this.lastTick > 4000) {               // new camera / file / stream (or a long gap): start over
          this.srcKey = key; if (this.cfg.autoLock && !this.manualOff) this.lock(F.now); else if (!this.engine) this.engine = SLock.create(this.opts());
        }
        this.lastTick = F.now;
        if (!this.engine || this.engine.state === 'idle') return;
        this.engine.set(this.opts());
        const r = this.engine.observe(SC.S.dets.map(d => ({ cls: d.cls, score: d.score, box: d.box })), F.now);
        if (!r) return;
        if (r.type === 'locked') {
          let extra = [];
          if (this.cfg.anon !== false && this.anon) {
            const g = grabGray();
            if (g) {
              this.anon.set(this.anonOpts());
              const sx = g.W / SC.S.W, sy = g.H / SC.S.H;
              extra = this.anon.lock(g.data, g.W, g.H, SC.S.dets.map(d => [d.box[0] * sx, d.box[1] * sy, d.box[2] * sx, d.box[3] * sy]));
              this.anonSize = g;
            }
          }
          const names = [...r.baseline.map(b => b.cls), ...extra.map(b => b.cls)];
          this.lockedAt = Date.now();
          this.emit('locked', `Locked ${names.length} object(s): ${names.join(', ') || 'none found — nothing to watch yet'}`, { severity: 'info' });
          this.refresh(); return;
        }
        this.lastResult = r;
        const hit = (type, msg, ids) => { ids.forEach(id => this.flagged.set(id, performance.now())); SC.draw(); this.emit(type, msg, { severity: 'alert' }); };
        for (const x of r.moved) hit('moved', `Locked object MOVED: ${x.obj.cls} (${x.obj.id}) shifted ~${x.mult.toFixed(1)}× its size`, [x.obj.id]);
        for (const x of r.missing) hit('missing', `Locked object MISSING: ${x.obj.cls} (${x.obj.id}) is gone`, [x.obj.id]);
        for (const x of r.added) hit('added', `NEW object appeared: ${x.cls}`, []);
        if (this.cfg.anon !== false && this.anon && this.anon.objects.length) {
          const g = grabGray();
          if (g) {
            this.anon.set(this.anonOpts());
            const a = this.anon.check(g.data, g.W, g.H);
            this.lastResult = { ...r, ok: r.ok + a.ok, moved: [...r.moved, ...a.moved], missing: [...r.missing, ...a.missing] };
            for (const x of a.moved) hit('moved', `${x.obj.cls} moved`, [x.obj.id]);
            for (const x of a.missing) hit('missing', `${x.obj.cls} missing`, [x.obj.id]);
          }
        }
        this.refresh();
      },
      draw(c, W, H) {
        const e = this.engine; if (!e || e.state !== 'armed') { if (e?.state === 'learning') { c.fillStyle = '#7dcfff'; c.fillText(`${spec.icon} learning the scene…`, 10, 22); } return; }
        const now = performance.now(); c.save(); c.setLineDash([6, 4]);
        const paint = (b, box) => {
          const bad = this.flagged.has(b.id); c.strokeStyle = c.fillStyle = bad ? '#ff2d2d' : '#7dcfff'; c.lineWidth = bad ? 4 : 2;
          c.strokeRect(...box); c.fillText(`${bad ? '⚠' : '🔒'} ${b.cls}`, box[0] + 3, Math.max(14, box[1] - 4));
        };
        for (const b of e.baseline) paint(b, b.box);
        for (const b of this.anonBoxes()) paint(b, b.box);
        c.restore(); c.fillStyle = '#7dcfff'; c.fillText(`${spec.icon} ${this.allLocked().length} locked`, 10, 22);
      },
      panel(el) {
        el.innerHTML = `<div class="row"><button data-lock class="primary">🔒 Lock now</button><button data-unlock>🔓 Unlock</button></div><div class="hint" data-state></div>`;
        el.querySelector('[data-lock]').onclick = () => { if (!SC.S.running) SC.toast('Start the camera / load a video first, then lock', 'warning'); this.lock(); };
        el.querySelector('[data-unlock]').onclick = () => this.unlock();
        this.stateEl = el.querySelector('[data-state]'); this.refresh();
      },
      refresh() {
        const e = this.engine, n = this.allLocked().length, st = !e || e.state === 'idle' ? (this.manualOff ? '🔓 unlocked' : 'waiting to lock') : e.state === 'learning' ? '⏳ learning the scene…' : `🔒 locked ${n} object(s)`;
        if (this.stateEl) this.stateEl.textContent = st + (this.lastResult ? ` · last check: ${this.lastResult.ok} in place, ${this.lastResult.moved.length} moved, ${this.lastResult.missing.length} missing` + (spec.alertNew ? `, ${this.lastResult.added.length} new` : '') : '');
      },
      stats() {
        const e = this.engine, anonN = this.anon?.objects.length || 0;
        return { State: !e || e.state === 'idle' ? 'unlocked' : e.state === 'learning' ? 'learning' : 'locked', 'Locked objects': (e?.baseline?.length || 0) + anonN, ...(anonN ? { 'Unnamed (Obj)': anonN } : {}), Moved: this.counts.moved || 0, Missing: this.counts.missing || 0, ...(spec.alertNew ? { New: this.counts.added || 0 } : {}) };
      },
    });
    setInterval(() => m.refresh(), 1000);
    return m;
  }
  return { make, STRICT };
})();
