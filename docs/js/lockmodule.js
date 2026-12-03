/* Pi Motion Cam web — shared module glue for "lock the scene and watch it": used by Locked state (modules/locked.js) and the
 * Farm monitor's Equipment watch (modules/equipment.js). The detection logic itself is js/lockwatch.js (SLock). */
'use strict';
const SLockUI = (() => {
  const STRICT = { high: 0.2, medium: 0.35, low: 0.6 };   // centre may shift this many object-sizes before it counts as "moved"
  const LABEL = { locked: '🔒 locked', moved: '↔️ moved', missing: '❓ missing', added: '➕ new object' };

  function make(spec) {
    const m = SC.register({
      id: spec.id, name: spec.name, icon: spec.icon, desc: spec.desc, schedule: true,
      defaults: Object.assign({ autoLock: true, strict: 'medium', intervalSec: 10, schedule: '', cooldown: 30 }, spec.defaults || {}),
      fields: [
        { k: 'autoLock', label: '🔒 Lock automatically when the camera / video starts', type: 'check' },
        { k: 'strict', label: 'Strictness', type: 'select', options: [['high', 'High — tiny shifts count'], ['medium', 'Medium (recommended)'], ['low', 'Low — only clear moves']] },
        { k: 'intervalSec', label: 'Compare every (s)', type: 'range', min: 3, max: 60, step: 1 },
        ...(spec.fields || []),
      ],
      typeLabel: t => LABEL[t] || t,
      engine: null, flagged: new Map(), srcKey: null, lastTick: 0, lastResult: null, manualOff: false, lockedAt: 0,
      opts() { const c = this.cfg; return { tol: STRICT[c.strict] ?? 0.35, intervalMs: c.intervalSec * 1000, alertNew: spec.alertNew, classes: spec.classes ? (c.classes || spec.classes) : null, lockPeople: false }; },
      lock(now) { this.engine = SLock.create(this.opts()); this.engine.arm(now ?? performance.now()); this.flagged.clear(); this.manualOff = false; this.lastResult = null; this.refresh(); },
      unlock() { this.engine?.disarm(); this.manualOff = true; this.flagged.clear(); this.refresh(); },
      onEnable() { this.srcKey = null; this.manualOff = false; },
      reset() { this.flagged.clear(); },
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
        if (r.type === 'locked') { this.lockedAt = Date.now(); this.emit('locked', `Locked ${r.baseline.length} object(s): ${r.baseline.map(b => b.cls).join(', ') || 'none found — nothing to watch yet'}`, { severity: 'info' }); this.refresh(); return; }
        this.lastResult = r;
        const hit = (type, msg, ids) => { ids.forEach(id => this.flagged.set(id, performance.now())); SC.draw(); this.emit(type, msg, { severity: 'alert' }); };
        for (const x of r.moved) hit('moved', `Locked object MOVED: ${x.obj.cls} (${x.obj.id}) shifted ~${x.mult.toFixed(1)}× its size`, [x.obj.id]);
        for (const x of r.missing) hit('missing', `Locked object MISSING: ${x.obj.cls} (${x.obj.id}) is gone`, [x.obj.id]);
        for (const x of r.added) hit('added', `NEW object appeared: ${x.cls}`, []);
        this.refresh();
      },
      draw(c, W, H) {
        const e = this.engine; if (!e || e.state !== 'armed') { if (e?.state === 'learning') { c.fillStyle = '#7dcfff'; c.fillText(`${spec.icon} learning the scene…`, 10, 22); } return; }
        const now = performance.now(); c.save(); c.setLineDash([6, 4]);
        for (const b of e.baseline) {
          const bad = this.flagged.has(b.id); c.strokeStyle = c.fillStyle = bad ? '#ff2d2d' : '#7dcfff'; c.lineWidth = bad ? 4 : 2;
          c.strokeRect(...b.box); c.fillText(`${bad ? '⚠' : '🔒'} ${b.cls}`, b.box[0] + 3, Math.max(14, b.box[1] - 4));
        }
        c.restore(); c.fillStyle = '#7dcfff'; c.fillText(`${spec.icon} ${e.baseline.length} locked`, 10, 22);
      },
      panel(el) {
        el.innerHTML = `<div class="row"><button data-lock class="primary">🔒 Lock now</button><button data-unlock>🔓 Unlock</button></div><div class="hint" data-state></div>`;
        el.querySelector('[data-lock]').onclick = () => { if (!SC.S.running) SC.toast('Start the camera / load a video first, then lock', 'warning'); this.lock(); };
        el.querySelector('[data-unlock]').onclick = () => this.unlock();
        this.stateEl = el.querySelector('[data-state]'); this.refresh();
      },
      refresh() {
        const e = this.engine, st = !e || e.state === 'idle' ? (this.manualOff ? '🔓 unlocked' : 'waiting to lock') : e.state === 'learning' ? '⏳ learning the scene…' : `🔒 locked ${e.baseline.length} object(s)`;
        if (this.stateEl) this.stateEl.textContent = st + (this.lastResult ? ` · last check: ${this.lastResult.ok} in place, ${this.lastResult.moved.length} moved, ${this.lastResult.missing.length} missing` + (spec.alertNew ? `, ${this.lastResult.added.length} new` : '') : '');
      },
      stats() {
        const e = this.engine;
        return { State: !e || e.state === 'idle' ? 'unlocked' : e.state === 'learning' ? 'learning' : 'locked', 'Locked objects': e?.baseline?.length || 0, Moved: this.counts.moved || 0, Missing: this.counts.missing || 0, ...(spec.alertNew ? { New: this.counts.added || 0 } : {}) };
      },
    });
    setInterval(() => m.refresh(), 1000);
    return m;
  }
  return { make, STRICT };
})();
