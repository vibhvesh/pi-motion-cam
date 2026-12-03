/* 9b. Vehicle log — counts vehicles crossing a line you draw, one way (A or B) or both ways, and logs the direction. */
(() => {
  const dirName = (L, sgn) => {                       // screen direction of crossing INTO side `sgn` of line L (a -> b); n+ = (-dy, dx)
    const dx = L[1][0] - L[0][0], dy = L[1][1] - L[0][1], nx = -dy * sgn, ny = dx * sgn;
    return Math.abs(nx) > Math.abs(ny) ? (nx > 0 ? '→ right' : '← left') : (ny > 0 ? '↓ down' : '↑ up');
  };
  SC.register({
    id: 'vehicle', name: 'Vehicle log', icon: '🚗', typeLabel: t => ({ dir_a: '🚗 crossed A', dir_b: '🚗 crossed B', seen: '🚗 seen' }[t] || t),
    desc: 'Draw a line across the road or gate. Each vehicle that crosses it is counted with its direction: A or B (the arrows show which is which). Choose "Both ways", or count only one way. Without a line it just logs each new vehicle.',
    defaults: { telegram: false, line: null, dir: 'both', classes: SC.VEHICLES.filter(v => v !== 'bicycle'), cooldown: 60 },
    geometry: ['line'],
    fields: [
      { k: 'dir', label: 'Count', type: 'select', options: [['both', 'Both ways'], ['pos', 'One way: A only'], ['neg', 'One way: B only']] },
      { k: 'classes', label: 'Vehicles', type: 'classes', options: SC.VEHICLES },
    ],
    onDetect(F) {
      const L = this.cfg.line;
      for (const t of F.tracks) {
        if (!this.cfg.classes.includes(t.cls)) continue;
        if (!L) { if (!t.flags.veh) { t.flags.veh = true; this.emit('seen', `Vehicle: ${t.cls} #${t.id}`, { trackId: t.id }); } continue; }
        const s = SC.geo.side(SC.geo.foot(t), L[0], L[1]), prev = t.flags.vside;
        if (s) t.flags.vside = s;
        if (!(prev && s && s !== prev)) continue;
        const into = s > 0 ? 'pos' : 'neg', key = into === 'pos' ? 'dir_a' : 'dir_b';          // A = crossing into the + side, B = into the - side
        if (this.cfg.dir !== 'both' && this.cfg.dir !== into) continue;
        const a = (this.counts.dir_a || 0) + (key === 'dir_a'), b = (this.counts.dir_b || 0) + (key === 'dir_b');
        this.emit(key, `${t.cls} #${t.id} crossed ${key === 'dir_a' ? 'A' : 'B'} (${dirName(L, s > 0 ? 1 : -1)}) · A ${a} · B ${b} · total ${a + b}`, { trackId: t.id });
      }
    },
    draw(c, W, H) {
      const L = this.cfg.line; if (!L) return;
      SC.drawPoly(c, L, W, H, '#7dcfff', null, false);
      const mx = (L[0][0] + L[1][0]) / 2 * W, my = (L[0][1] + L[1][1]) / 2 * H, dx = (L[1][0] - L[0][0]) * W, dy = (L[1][1] - L[0][1]) * H, n = Math.hypot(dx, dy) || 1;
      for (const [sgn, tag] of [[1, 'A'], [-1, 'B']]) {
        const off = this.cfg.dir === 'both' || (this.cfg.dir === 'pos') === (sgn > 0), ax = -dy / n * 34 * sgn, ay = dx / n * 34 * sgn;
        c.strokeStyle = c.fillStyle = off ? '#7dcfff' : '#565f89'; c.beginPath(); c.moveTo(mx, my); c.lineTo(mx + ax, my + ay); c.stroke();
        c.beginPath(); c.arc(mx + ax, my + ay, 6, 0, 7); c.fill(); c.fillText(`${tag} ${dirName(L, sgn)}`, mx + ax * 1.2 + 4, my + ay * 1.2 + 4);
      }
      c.fillStyle = '#7dcfff'; c.fillText(`🚗 A ${this.counts.dir_a || 0} · B ${this.counts.dir_b || 0}`, 10, H - 10);
    },
    stats() { const a = this.counts.dir_a || 0, b = this.counts.dir_b || 0, o = { 'Crossed A': a, 'Crossed B': b, Total: a + b }; if (this.counts.seen) o['Seen (no line)'] = this.counts.seen; return o; },
  });
})();
