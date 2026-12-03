/* 8. Crowd / occupancy — live people count (raw + corrected). Type the real number into "Correct count" and the module learns
 * a correction factor / offset (js/occlearn.js) that is applied to all future counts. Corrections are kept in localStorage. */
(() => {
  const KEY = 'occ_corrections';
  const m = SC.register({
    id: 'occupancy', name: 'Crowd / occupancy', icon: '👥',
    desc: 'Shows how many people are in view (or inside a zone): the raw detector count and the corrected count. If it is wrong, type the real number under "Correct count" — it learns from your corrections. Alerts when the corrected count stays above the limit.',
    defaults: { zones: [], max: 5, holdSec: 5, cooldown: 120 },
    geometry: ['zones'],
    fields: [
      { k: 'max', label: 'Max. people', type: 'range', min: 1, max: 50, step: 1 },
      { k: 'holdSec', label: 'Over limit for (s)', type: 'range', min: 1, max: 60, step: 1 },
    ],
    raw: 0, now: 0, model: SOcc.fit(SC.LS.get(KEY, [])),
    samples() { return SC.LS.get(KEY, []); },
    correct(actual) {
      actual = Math.max(0, Math.round(+actual)); if (!Number.isFinite(actual)) return;
      const s = this.samples(); s.push({ t: Date.now(), raw: this.raw, actual }); SC.LS.set(KEY, s.slice(-200));
      this.model = SOcc.fit(s); this.now = SOcc.apply(this.raw, this.model); this.refresh();
      SC.toast(`Thanks — raw ${this.raw}, you said ${actual}. Now ${SOcc.describe(this.model)}`);
    },
    clearCorrections() { SC.LS.set(KEY, []); this.model = SOcc.fit([]); this.now = this.raw; this.refresh(); },
    onDetect(F) {
      const n = F.people.filter(t => !this.cfg.zones.length || this.cfg.zones.some(z => SC.geo.inPoly(SC.geo.foot(t), z.points))).length;
      this.raw = n; this.now = SOcc.apply(n, this.model); this.counts.peak = Math.max(this.counts.peak || 0, this.now);
      if (this.now <= this.cfg.max) { this.since = null; this.alerted = false; return; }
      this.since ||= F.now;
      if (!this.alerted && F.now - this.since >= this.cfg.holdSec * 1000) { this.alerted = true; this.emit('over_limit', `Occupancy ${this.now} (raw ${n}) exceeds limit ${this.cfg.max}`, { severity: 'warning' }); }
    },
    draw(c, W, H) {
      for (const z of this.cfg.zones) SC.drawPoly(c, z.points, W, H, '#7dcfff', z.name);
      const txt = `👥 ${this.now} (raw ${this.raw}) / ${this.cfg.max}`, w = c.measureText(txt).width + 12;
      c.fillStyle = 'rgba(0,0,0,.55)'; c.fillRect(W - w - 4, 4, w, Math.max(20, W / 40)); c.fillStyle = this.now > this.cfg.max ? '#f7768e' : '#7dcfff'; c.fillText(txt, W - w + 2, 4 + Math.max(15, W / 52));
    },
    panel(el) {
      el.innerHTML = `<div class="occ"><div class="occnums"><span>Raw <b data-raw>0</b></span><span>Corrected <b data-cor>0</b></span></div>
        <div class="row"><input type="number" min="0" max="999" inputmode="numeric" placeholder="Actual number of people" data-actual><button class="primary" data-save>✔ Correct count</button></div>
        <div class="hint" data-model></div><div class="row"><button class="small" data-clear>Forget corrections</button></div></div>`;
      const inp = el.querySelector('[data-actual]');
      el.querySelector('[data-save]').onclick = () => { if (inp.value === '') return SC.toast('Type the real number of people first', 'warning'); this.correct(inp.value); inp.value = ''; };
      inp.addEventListener('keydown', e => { if (e.key === 'Enter') el.querySelector('[data-save]').click(); });
      el.querySelector('[data-clear]').onclick = () => { if (confirm('Forget all count corrections?')) this.clearCorrections(); };
      this.el = el; this.refresh();
    },
    refresh() { const el = this.el; if (!el) return; el.querySelector('[data-raw]').textContent = this.raw; el.querySelector('[data-cor]').textContent = this.now; el.querySelector('[data-model]').textContent = 'Correction: ' + SOcc.describe(this.model); },
    stats() { return { 'Now (corrected)': this.now, 'Raw': this.raw, 'Peak today': this.counts.peak || 0, 'Over-limit alerts': this.counts.over_limit || 0 }; },
  });
  setInterval(() => m.refresh(), 700);
})();
