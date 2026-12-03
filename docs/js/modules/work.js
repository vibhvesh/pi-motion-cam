/* Farm monitor · Work activity — is work being done? People in view + repetitive (periodic) motion = work in progress.
 * Repeated actions (digging, hammering, sweeping, lifting, milking…) are found as a periodic signal — either the motion energy
 * around the people, or a person's box going up/down/sideways — and the cycle rate is estimated (js/workcycle.js). */
(() => {
  const L = SWork, HZ = 10, SPAN = 12000, MINAMP = 0.08;
  const m = SC.register({
    id: 'work', name: 'Work activity', icon: '🛠️', schedule: true,
    desc: 'Detects that work is being done: at least one person plus repetitive motion. Counts repeated actions and their rate and reports e.g. "work in progress: ~24 repeated actions/min, 2 people". Optionally draw a zone to watch only that area.',
    defaults: { zones: [], sensitivity: 'medium', summarySec: 60, schedule: '', cooldown: 60 },
    geometry: ['zones'],
    fields: [
      { k: 'sensitivity', label: 'Sensitivity', type: 'select', options: [['high', 'High — slow / small repeated motions'], ['medium', 'Medium (recommended)'], ['low', 'Low — only clear repetitive work']] },
      { k: 'summarySec', label: 'Progress report every (s)', type: 'range', min: 15, max: 600, step: 15 },
    ],
    typeLabel: t => ({ work_started: '🛠️ work started', work_summary: '🛠️ work in progress', work_stopped: '🛠️ work stopped' }[t] || t),
    eBuf: [], lastA: 0, since: null, lastGood: 0, working: false, rate: 0, people: 0, strength: 0, total: 0, workMs: 0, lastSum: 0, lastTick: 0, started: 0,
    thr() { return { high: 0.3, medium: 0.5, low: 0.65 }[this.cfg.sensitivity] ?? 0.4; },
    inZone(t) { return !this.cfg.zones.length || this.cfg.zones.some(z => SC.geo.inPoly(SC.geo.foot(t), z.points)); },
    peopleNow(now) { return [...SC.S.tracks.values()].filter(t => t.cls === 'person' && now - t.last < 900 && this.inZone(t)); },
    onEnable() { this.reset(); },
    reset() { this.eBuf = []; this.since = null; this.working = false; this.recent = []; this.recentS = []; this.rate = 0; this.people = 0; this.total = 0; this.workMs = 0; this.strength = 0; },
    onFast(S, now) {                       // motion energy inside the (expanded) region of the people, ~10 Hz
      if (!this.active() || now - (this.eBuf.at(-1)?.[0] ?? 0) < 1000 / HZ) return;
      const ppl = this.peopleNow(now); if (!ppl.length || !S.mask) { return; }
      const k = S.SW / S.W; let x0 = 1e9, y0 = 1e9, x1 = 0, y1 = 0;
      for (const t of ppl) { const [x, y, w, h] = t.box; x0 = Math.min(x0, x - w * .15); y0 = Math.min(y0, y - h * .15); x1 = Math.max(x1, x + w * 1.15); y1 = Math.max(y1, y + h * 1.15); }
      x0 = Math.max(0, Math.floor(x0 * k)); y0 = Math.max(0, Math.floor(y0 * k)); x1 = Math.min(S.SW, Math.ceil(x1 * k)); y1 = Math.min(S.SH, Math.ceil(y1 * k));
      let ch = 0, n = 0; for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { ch += S.mask[y * S.SW + x]; n++; }
      if (n) { if (this.eBuf.length && now - this.eBuf.at(-1)[0] > 2000) this.eBuf = []; this.eBuf.push([now, ch / n]); while (this.eBuf.length && now - this.eBuf[0][0] > SPAN) this.eBuf.shift(); }
    },
    analyse(now, ppl) {                    // best periodic signal among region energy and each person's box motion
      const opt = { minStrength: this.thr() }, cands = [];
      if (this.eBuf.length > 15 && this.eBuf.at(-1)[0] - this.eBuf[0][0] > 5000) { const r = L.periodicity(L.resample(this.eBuf, 1 / HZ), 1 / HZ, opt); if (r) cands.push({ ...r, src: 'region' }); }
      for (const t of ppl) {
        const h = t.hist.filter(p => now - p[0] < SPAN); if (h.length < 10 || h.at(-1)[0] - h[0][0] < 5000) continue;
        for (const [name, f] of [['up/down', p => p[2] / p[4]], ['height', p => p[4] / p[4]], ['sideways', p => p[1] / p[4]], ['width', p => p[3] / p[4]]]) {
          const ref = h.at(-1)[4]; const r = L.periodicity(L.resample(h.map(p => [p[0], name === 'height' ? p[4] / ref : name === 'width' ? p[3] / ref : f(p)]), 1 / HZ), 1 / HZ, opt); if (r && r.amp >= MINAMP) cands.push({ ...r, src: name });   // detector jitter on a standing person is a few % of the box; real work swings it by >= 8 %
        }
      }
      cands.sort((a, b) => b.strength - a.strength); this.cands = cands; let top = cands[0] || null;
      if (top) for (const k of [3, 2]) {   // a signal also repeats at 2x/3x its real period: if a clearly-present box-motion candidate has period/k, that is the fundamental (not the region energy: |velocity| naturally repeats twice per cycle)
        const f = cands.find(c => c.src !== 'region' && Math.abs(c.period * k - top.period) <= 0.12 * top.period && c.strength >= Math.max(0.6, 0.5 * top.strength));
        if (f) { top = f; break; }
      }
      return top;
    },
    msg(prefix) { return `${prefix}: ~${Math.round(this.rate)} repeated actions/min, ${this.people} ${this.people === 1 ? 'person' : 'people'}`; },
    onDetect(F) {
      if (F.detOff || !this.active()) return;
      const now = F.now; if (now - this.lastA < 1000) return; const dt = this.lastA ? now - this.lastA : 0; this.lastA = now;
      const ppl = this.peopleNow(now); this.people = ppl.length;
      if (this.working) this.workMs += dt;
      if (!ppl.length) { this.since = null; if (this.working && now - this.lastGood > 8000) this.stop(now, 'nobody in view'); return; }
      this.since ||= now;
      if (now - this.since < 4000) return;
      let best = this.analyse(now, ppl);
      if (best) { (this.recent ||= []).push(best.rate); (this.recentS ||= []).push(best.strength); if (this.recent.length > 4) { this.recent.shift(); this.recentS.shift(); } } else { this.recent = []; this.recentS = []; }
      if (best && !this.working && !(this.recent.length >= 4 && Math.max(...this.recent) <= 1.3 * Math.min(...this.recent) && this.recentS.reduce((a, b) => a + b, 0) / this.recentS.length >= 0.6)) best = null;   // noise has a different "rate" every second; real work keeps its rhythm
      if (best) { this.rate = best.rate; this.strength = best.strength; this.lastGood = now; this.src = best.src; this.total += best.rate / 60 * dt / 1000; }
      if (best && !this.working) { this.working = true; this.started = now; this.lastSum = now; this.workMs = 0; SC.draw(); this.emit('work_started', this.msg('Work in progress'), { severity: 'info' }); }
      else if (this.working && best && now - this.lastSum >= this.cfg.summarySec * 1000) { this.lastSum = now; SC.draw(); this.emit('work_summary', this.msg('Work in progress') + ` · ~${Math.round(this.total)} repeated actions so far`, { severity: 'info' }); }
      else if (this.working && !best && now - this.lastGood > 8000) this.stop(now, 'no more repetitive motion');
    },
    stop(now, why) {
      this.working = false; this.emit('work_stopped', `Work stopped (${why}) after ${Math.round(this.workMs / 1000)} s · ~${Math.round(this.total)} repeated actions in total`, { severity: 'info' }); this.rate = 0;
    },
    draw(c, W, H) {
      const txt = this.working ? `🛠️ work in progress · ~${Math.round(this.rate)}/min · ${this.people} ${this.people === 1 ? 'person' : 'people'}` : `🛠️ no work detected${this.people ? ` · ${this.people} present` : ''}`, fs = Math.max(13, W / 48);
      c.font = `${fs}px system-ui`; c.fillStyle = 'rgba(0,0,0,.55)'; c.fillRect(0, 0, c.measureText(txt).width + 14, fs + 10); c.fillStyle = this.working ? '#9ece6a' : '#a9b1d6'; c.fillText(txt, 6, fs + 1);
      for (const z of this.cfg.zones) SC.drawPoly(c, z.points, W, H, '#9ece6a', z.name);
    },
    stats() { return { Status: this.working ? `work in progress: ~${Math.round(this.rate)} repeated actions/min, ${this.people} ${this.people === 1 ? 'person' : 'people'}` : 'no work detected', 'Repeated actions (total)': Math.round(this.total), 'Work time (s)': Math.round(this.workMs / 1000), 'People now': this.people }; },
  });
})();
