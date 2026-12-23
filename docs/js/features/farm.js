/* Feature 1 · Farm — cattle, other animals and people entering a zone. Entry rules: js/logic/farmlogic.js */
'use strict';
(() => {
  const { S } = SC, D = SDraw, L = SFarmLogic;
  const KIND = { cattle: { icon: '🐄', name: 'Cattle', color: D.AMBER }, animal: { icon: '🐕', name: 'Animal', color: '#ff7eb6' }, human: { icon: '🧍', name: 'Human', color: D.GREEN } };
  const ZERO = () => ({ cattle: 0, animal: 0, human: 0 });
  let engine = L.create(), inside = ZERO(), perZone = [], total = ZERO(), hits = new Map(), banner = null, seen = [];

  SC.register({
    id: 'farm', name: 'Farm', icon: '🐄', sub: 'Cattle, animals, people in a zone',
    defaults: { zones: [], alertCattle: true, alertAnimal: true, alertHuman: true },
    types: { cattle_entry: 'Cattle entry', animal_entry: 'Animal entry', human_entry: 'Human entry', already_inside: 'Already inside' },
    confOf: (cls, c) => cls === 'person' ? c : Math.min(c, 0.3),   // animals: at 0.3 the detector is still right ~95 % of the time and finds more of them
    start() { engine = L.create(); inside = ZERO(); perZone = []; total = ZERO(); hits.clear(); banner = null; seen = []; },
    onDetect({ now, tracks }) {
      seen = tracks.filter(t => L.kindOf(t.cls)); const zones = this.zones();
      const r = engine.step({ now, zones, tracks: seen.map(t => ({ id: t.id, cls: t.cls, first: t.first, foot: SC.geo.foot(t.box), t })) });
      inside = r.inside; perZone = r.perZone;
      if (r.already) this.emit('already_inside', 'Already inside at the start: ' + this.count(r.already), {});
      for (const e of r.entries) {
        const k = KIND[e.kind], z = zones[e.zi], what = e.track.cls === 'person' ? 'Person' : e.track.cls[0].toUpperCase() + e.track.cls.slice(1), on = this.cfg['alert' + k.name];
        total[e.kind]++; hits.set(e.track.id, now); banner = { text: `${k.name.toUpperCase()} ENTRY`, until: now + 3500 };
        this.emit(e.kind + '_entry', `${what} entered ${z.full ? 'the picture' : z.name}. Inside now: ${this.count(inside)}`, { sev: on ? 'alert' : 'info', crop: SEvents.crop(e.track.t.box), data: { cls: e.track.cls, zone: z.name } });
      }
    },
    count: c => L.KINDS.filter(k => c[k]).map(k => `${c[k]} ${k === 'human' ? (c[k] > 1 ? 'people' : 'person') : k === 'animal' ? (c[k] > 1 ? 'animals' : 'animal') : 'cattle'}`).join(', ') || 'nobody',
    draw(c) {
      const now = performance.now();
      this.zones().forEach((z, i) => { const n = perZone[i] || ZERO(); D.zone(c, z, D.BLUE, `${z.name}: ${n.cattle} cattle, ${n.animal} animals, ${n.human} people`); });
      for (const t of SPipe.tracker.tracks.values()) {
        const kind = L.kindOf(t.cls); if (!kind || now - t.last > 1500) continue; const hit = now - (hits.get(t.id) || -1e9) < 4000;
        D.box(c, t.box, hit ? D.RED : KIND[kind].color, `${t.cls} ${Math.round(t.score * 100)}%`, { thick: hit ? 2 : 1 });
        c.fillStyle = hit ? D.RED : KIND[kind].color; c.beginPath(); c.arc(t.box[0] + t.box[2] / 2, t.box[1] + t.box[3], Math.max(4, S.W / 170), 0, 7); c.fill();   // the feet decide
      }
      if (banner && now < banner.until) { const s = Math.max(18, S.W / 26); c.font = `600 ${s}px system-ui`; D.tag(c, banner.text, (S.W - c.measureText(banner.text).width) / 2, 6, D.RED, '#fff', s); }
    },
    panel(el) {
      el.innerHTML = UI.zoneHTML(this, 'Draw the zone to guard. Without a zone the whole picture is watched.') + '<div class="kpis" data-kpis></div><h3>Alert me about</h3>' +
        UI.checks(this, [['alertCattle', '🐄 Cattle (cow, buffalo, sheep, goat, horse)'], ['alertAnimal', '🐕 Other animals (dog, cat, bird, elephant…)'], ['alertHuman', '🧍 People']]) + '<p class="hint">Switched-off types are still logged, without a sound or Telegram message.</p>';
      UI.bind(this, el);
    },
    refresh(el) { el.querySelector('[data-kpis]').innerHTML = L.KINDS.map(k => `<div><b>${total[k]}</b><span>${KIND[k].icon} ${KIND[k].name} entries</span><i>${inside[k]} inside now</i></div>`).join(''); },
  });
})();
