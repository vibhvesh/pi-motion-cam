/* Feature 4 · Car plates — every passing vehicle gets a marked photo. The plate is found and read (two small neural nets); when that
 * fails the photo is still saved, marked "PLATE NOT DETECTED" or "UNREADABLE PLATE". Text rules: js/logic/platetext.js */
'use strict';
(() => {
  const { S, esc } = SC, D = SDraw, VEH = ['car', 'truck', 'bus', 'motorcycle'], TRIES = 12;
  let recs = new Map(), stats = { vehicles: 0, read: 0, failed: 0 }, recent = new Map();
  const edge = b => (b[0] < 4) + (b[1] < 4) + (b[0] + b[2] > S.W - 4) + (b[1] + b[3] > S.H - 4);

  function photo(r, text, ok) {   // the marked picture of this vehicle
    const b = r.best, c = SEvents.canvas(b.pic.width, b.pic.height), x = c.getContext('2d'), col = ok ? D.GREEN : D.RED; x.drawImage(b.pic, 0, 0);
    D.box(x, b.box, col, null, { thick: 2.2 }); if (b.plate) D.box(x, b.plate, D.AMBER, null, { thick: 1.4, dash: !ok });
    const s = Math.max(20, S.W / 24); D.tag(x, text, b.box[0], b.box[1] - s - 8 < 0 ? b.box[1] : b.box[1] - s - 8, col, ok ? '#000' : '#fff', s);
    if (r.crop) { const w = S.W * 0.28, h = w * r.crop.height / r.crop.width; x.drawImage(r.crop, 6, S.H - h - 6, w, h); x.strokeStyle = col; x.lineWidth = 3; x.strokeRect(6, S.H - h - 6, w, h); }
    return SEvents.stamp(c);
  }
  const F = SC.register({
    id: 'plates', name: 'Car plates', icon: '🚗', sub: 'Read plates, photo of every car',
    defaults: { minVeh: 10, indianOnly: false, watch: '' },
    types: { plate_read: 'Plate read', plate_unreadable: 'Unreadable plate', plate_missing: 'Plate not detected' },
    confOf: (cls, c) => VEH.includes(cls) ? c : 2,   // vehicles only
    start() { recs = new Map(); recent.clear(); stats = { vehicles: 0, read: 0, failed: 0 }; },
    finish() { for (const r of recs.values()) this.close(r, true); recs.clear(); },
    async onDetect({ now, tracks, alive }) {
      for (const t of tracks) {
        if (!VEH.includes(t.cls) || t.box[2] < S.W * this.cfg.minVeh / 100) continue;
        let r = recs.get(t.id); if (!r) { r = { id: t.id, first: now, tries: 0, next: 0, vote: SPlate.vote({ indianOnly: this.cfg.indianOnly }), best: null, crop: null, cropQ: 0, seen: false, done: null, area: 0 }; recs.set(t.id, r); }
        r.cls = t.cls; r.last = now; r.box = t.box; r.hits = t.hits; const area = t.box[2] * t.box[3], q = area * (1 - 0.3 * edge(t.box));
        if (!r.best || !r.best.plate && q > r.area * 1.1) { r.area = q; r.best = { pic: SEvents.frame(), box: t.box, plate: null, q: 0 }; }   // biggest complete view so far
      }
      const todo = [...recs.values()].filter(r => r.last === now && now >= r.next && (!r.done || r.done !== 'plate_read' && r.box[2] * r.box[3] > 1.25 * r.doneArea)).sort((a, b) => a.tries - b.tries || b.area - a.area).slice(0, 2);
      for (const r of todo) {
        r.tries++; r.next = now + 250; const [x, y, w, h] = r.box, found = await SEngine.plates(S.shot, SC.geo.src([x - w * 0.04, y - h * 0.04, w * 1.08, h * 1.1]), 0.3); if (!alive()) return;
        const others = tracks.filter(t => VEH.includes(t.cls) && t.id !== r.id).map(t => t.box), p = found.find(f => SPlate.belongs(SC.geo.view(f.box), r.box, others)); if (!p) continue;
        const pb = SC.geo.view(p.box), q = p.score * p.box[2]; if (p.score >= 0.45) r.seen = true;
        if (q > (r.best.q || 0)) r.best = { pic: SEvents.frame(), box: r.box, plate: pb, q };
        if (p.box[2] < 28) continue;   // under ~28 pixels wide no letter can be read
        const o = await SEngine.ocr(S.shot, [p.box[0] - p.box[2] * 0.02, p.box[1] - p.box[3] * 0.04, p.box[2] * 1.04, p.box[3] * 1.08]); if (!alive()) return;
        const cut = SEvents.crop(pb, 0.08), cq = q * o.conf; if (cq > r.cropQ) { r.cropQ = cq; r.crop = cut; }
        const rd = r.vote.add(o.text, o.conf); if (rd && cq > (rd.q || 0)) Object.assign(rd, { q: cq, crop: cut, view: { pic: SEvents.frame(), box: r.box, plate: pb, q } });   // the photo of a read must show that very plate
        const win = r.vote.winner(); if (win) r.text = win.plate;
        if (win?.sure) this.close(r);
      }
      for (const r of [...recs.values()]) {
        const gone = now - r.last;
        if (!r.done && (gone > 1500 || r.tries >= TRIES && now - r.first > 6000)) this.close(r); if (gone > 5000) recs.delete(r.id);
      }
    },
    close(r) {
      if (r.done === 'plate_read' || !r.best || r.hits < 2 && !S.still) return; const w = r.vote.winner(), ok = w && (w.sure || w.conf >= 0.85 && w.plate.length >= 6), name = r.cls[0].toUpperCase() + r.cls.slice(1);
      if (r.done && !ok) return; const again = !!r.done; r.done = ok ? 'plate_read' : r.seen ? 'plate_unreadable' : 'plate_missing'; r.doneArea = r.box[2] * r.box[3]; r.text = ok ? w.plate : null;
      if (!again) stats.vehicles++; if (ok) { stats.read++; if (again) stats.failed--; } else stats.failed++;
      if (ok) {
        if (w.view) { r.best = w.view; r.crop = w.crop; }
        if (Date.now() - (recent.get(w.plate) || 0) < 60000) { stats.vehicles--; stats.read--; return; } recent.set(w.plate, Date.now());   // same car, new track number
        const hit = this.cfg.watch.toUpperCase().split(/[\s,;]+/).map(p => p.replace(/[^A-Z0-9]/g, '')).includes(w.plate);
        this.emit('plate_read', `${hit ? 'WATCHLIST: ' : ''}${name} ${w.plate}${w.sure ? '' : ' (please check)'}`, { sev: hit ? 'alert' : 'info', photo: photo(r, w.plate, true), crop: r.crop, data: { plate: w.plate, conf: Math.round(w.conf * 100), vehicle: r.cls, indian: w.indian } });
      } else { const text = r.seen ? 'UNREADABLE PLATE' : 'PLATE NOT DETECTED'; this.emit(r.done, `${name}: ${text.toLowerCase()}. Photo saved.`, { sev: 'warning', photo: photo(r, text, false), crop: r.crop || null, data: { plate: null, vehicle: r.cls } }); }
    },
    draw(c) {
      const now = performance.now();
      for (const r of recs.values()) { if (now - r.last > 1200) continue; const bad = r.done && r.done !== 'plate_read'; D.box(c, r.box, bad ? D.RED : r.text ? D.GREEN : D.BLUE, r.text || (bad ? (r.seen ? 'UNREADABLE PLATE' : 'PLATE NOT DETECTED') : r.cls + ': looking for plate'), { thick: 1.4 }); }
    },
    panel(el) {
      el.innerHTML = '<div class="kpis" data-kpis></div><h3>Settings</h3>' + UI.slider(this, 'minVeh', 'Ignore vehicles narrower than', 4, 40, 1, '% of the picture') + UI.checks(this, [['indianOnly', 'Accept only Indian plates (like GJ06AB1234)']]) +
        `<label>Alert for these plates <input data-k="watch" value="${esc(this.cfg.watch)}" placeholder="GJ06AB1234, MH12CD5678" autocapitalize="characters" autocomplete="off"></label><p class="hint">Best results: camera 3 to 6 m from the car, plate at least 60 pixels wide, car slow or stopped.</p>`;
      UI.bind(this, el);
    },
    refresh(el) { el.querySelector('[data-kpis]').innerHTML = [[stats.vehicles, '🚗 Vehicles'], [stats.read, '✅ Plates read'], [stats.failed, '📸 Photo only']].map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join(''); },
  });
  F.recs = () => recs;
})();
