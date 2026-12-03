/* Motion snapshots — SIZE-RELATIVE: alert only when a tracked object has moved at least its own size (bbox width / height).
 * A small object triggers after moving a short distance, a big one has to move further: displacement >= multiplier x its own size. */
SC.register({
  id: 'motion', name: 'Motion snapshots', icon: '📸',
  desc: 'Takes a snapshot when a tracked object moves at least its own size (its box width sideways or height up/down) — so small and large objects are judged fairly and jitter does not trigger. Set the multiplier: 1.0 = one body-size.',
  defaults: { enabled: true, mult: 1.0, who: 'all', windowSec: 4, cooldown: 10 },
  fields: [
    { k: 'mult', label: 'Must move this many × its own size', type: 'range', min: 0.3, max: 5, step: 0.1 },
    { k: 'who', label: 'Objects', type: 'select', options: [['all', 'Everything detected'], ['person', 'People only']] },
    { k: 'windowSec', label: 'Within (s)', type: 'range', min: 1, max: 8, step: 0.5 },
  ],
  last: 0, motionOnly: true,   // also runs when the object detector is unavailable (F.detOff)
  moved(t, now) {            // -> multiple of its own size (max of dx/width, dy/height) over the window, or 0
    const k = this.cfg.windowSec * 1000, [, cx, cy, w, h] = t.hist[t.hist.length - 1] || [0, 0, 0, 1, 1];
    let best = 0;
    for (const [ht, x, y] of t.hist) { if (now - ht > k) continue; best = Math.max(best, Math.abs(cx - x) / Math.max(w, 1), Math.abs(cy - y) / Math.max(h, 1)); }
    return best;
  },
  onDetect(F) {
    if (F.detOff) { if (F.moving && F.now - this.last >= this.cfg.cooldown * 1000) { this.last = F.now; this.emit('motion', 'Motion (detector off — motion-only fallback)', { motionOnly: true }); } return; }
    if (F.now - this.last < this.cfg.cooldown * 1000) return;
    for (const t of F.tracks) {
      if (this.cfg.who === 'person' && t.cls !== 'person') continue;
      if (t.hist.length < 3 || t.flags.mv && F.now - t.flags.mv < this.cfg.cooldown * 1000) continue;
      const x = this.moved(t, F.now);
      if (x >= this.cfg.mult) { t.flags.mv = F.now; this.last = F.now; SC.draw(); this.emit('motion', `Motion: ${t.cls} #${t.id} moved ${x.toFixed(1)}× its size (limit ${this.cfg.mult}×)`, { trackId: t.id }); return; }
    }
  },
  stats() { return { Snapshots: this.counts.motion || 0 }; },
});
