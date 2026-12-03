/* 12. Farm boundary — livestock (cattle) entry ALERT + human entry LOG inside a boundary the user draws.
 * Pure entry logic lives in js/farmlogic.js (SFarmLogic); this file is only the module glue: settings, events, drawing. */
(() => {
  const { $, LS } = SC;
  const L = SFarmLogic;
  const KINDS = { cattle_entry: '🐄 livestock entry', human_entry: '🧍 human entry' };
  let engine = L.create(), last = { inside: { cattle: 0, human: 0 }, perZone: [] }, banner = null;

  const m = SC.register({
    id: 'farm', name: 'Farm boundary (cattle & people)', icon: '🐄', schedule: true,
    desc: 'Draw the boundary of your field / yard. 🐄 Cattle (cow, sheep, horse; optionally dog) ALERT when one goes from outside to inside the boundary (bottom-centre of the box crosses the line). 🧍 People entering are logged as their own event. Each has its own switch. Animals already inside when you start are not reported.',
    defaults: { zones: [], cattleEntry: true, humanEntry: true, classes: ['cow', 'sheep', 'horse'], cooldown: 30 },
    geometry: ['zones'], zoneName: 'Boundary',
    fields: [
      { k: 'cattleEntry', label: '🐄 Alert when cattle / livestock enter the boundary', type: 'check' },
      { k: 'humanEntry', label: '🧍 Log when a person enters the boundary', type: 'check' },
      { k: 'classes', label: 'Counts as cattle / animal', type: 'classes', options: ['cow', 'sheep', 'horse', 'dog'] },
    ],
    typeLabel: t => KINDS[t] || t,
    needsDraw() { return this.cfg.enabled && !this.cfg.zones.length; },   // file/video starts paused so the boundary can be drawn
    onEnable() { engine.reset(); },
    reset() { engine.reset(); last = { inside: { cattle: 0, human: 0 }, perZone: [] }; },
    onDetect(F) {
      if (!this.active()) return;
      if (F.detOff) return;
      const cfg = this.cfg, zones = cfg.zones;
      if (!zones.length) { last = { inside: { cattle: 0, human: 0 }, perZone: [] }; return; }
      const tracks = F.tracks.filter(t => t.cls === 'person' || cfg.classes.includes(t.cls)).map(t => ({ id: t.id, cls: t.cls, first: t.first, foot: SC.geo.foot(t), ref: t }));
      const r = engine.step({ now: F.now, tracks, zones, cattle: cfg.classes, cooldownMs: (cfg.cooldown ?? 30) * 1000, kinds: { cattle: cfg.cattleEntry !== false, human: cfg.humanEntry !== false } });
      last = r;
      for (const e of r.entries) {
        const t = e.track.ref, zn = zones[e.zi].name, inside = `now inside: ${r.inside.cattle} cattle · ${r.inside.human} people`;
        t.flags.farmHit = performance.now(); banner = { until: performance.now() + 3500, kind: e.kind, text: e.kind === 'cattle' ? `🚨 ${e.label.toUpperCase()} ENTRY` : '🧍 HUMAN ENTRY' };
        SC.draw();   // repaint with this frame's boxes + highlight so the event snapshot shows the animal inside the boundary
        if (e.kind === 'cattle') this.emit('cattle_entry', `${e.label === 'livestock' ? 'Livestock' : 'Animal'} entry: ${t.cls} #${t.id} entered "${zn}" (${inside})`, { severity: 'alert', trackId: t.id });
        else this.emit('human_entry', `Human entry: person #${t.id} entered "${zn}" (${inside})`, { severity: 'warning', trackId: t.id });
      }
    },
    draw(c, W, H) {
      const on = this.active(), col = on ? '#ffb000' : '#565f89', now = performance.now();
      this.cfg.zones.forEach((z, i) => {
        const pz = last.perZone[i] || { cattle: 0, human: 0 };
        SC.drawPoly(c, z.points, W, H, col, `${z.name}${on ? ` · 🐄 ${pz.cattle} · 🧍 ${pz.human}` : ' (inactive)'}`);
      });
      for (const t of SC.S.tracks.values()) {
        if (now - t.last > 600) continue;
        const kind = L.kindOf(t.cls, this.cfg.classes); if (!kind) continue;
        const [x, y, w, h] = t.box, hit = t.flags.farmHit && now - t.flags.farmHit < 3500;
        if (hit) { c.save(); c.strokeStyle = '#ff2d2d'; c.lineWidth = Math.max(4, W / 160); c.strokeRect(x - 2, y - 2, w + 4, h + 4); c.restore(); }
        c.fillStyle = kind === 'cattle' ? '#ffb000' : '#9ece6a'; c.fillText(L.labelOf(t.cls).toUpperCase(), x + 3, Math.min(H - 4, y + h + Math.max(13, W / 48)));
        const p = SC.geo.foot(t); c.beginPath(); c.arc(p[0] * W, p[1] * H, Math.max(3, W / 200), 0, 7); c.fill();   // the foot-point that is tested against the boundary
      }
      c.fillStyle = 'rgba(0,0,0,.55)'; const hud = `Boundary · 🐄 ${last.inside.cattle} cattle inside · 🧍 ${last.inside.human} people inside`, fs = Math.max(13, W / 48);
      c.font = `${fs}px system-ui`; c.fillRect(0, H - fs - 10, c.measureText(hud).width + 14, fs + 10); c.fillStyle = '#fff'; c.fillText(hud, 6, H - 7);
      if (banner && now < banner.until) {
        c.font = `bold ${Math.max(16, W / 28)}px system-ui`; const tw = c.measureText(banner.text).width + 24;
        c.fillStyle = banner.kind === 'cattle' ? 'rgba(220,30,30,.88)' : 'rgba(60,140,40,.88)'; c.fillRect((W - tw) / 2, 8, tw, Math.max(30, W / 24) + 8); c.fillStyle = '#fff'; c.fillText(banner.text, (W - tw) / 2 + 12, 8 + Math.max(24, W / 30));
        c.font = `${fs}px system-ui`;
      }
    },
    stats() { return { 'Cattle entries': this.counts.cattle_entry || 0, 'Human entries': this.counts.human_entry || 0, 'Cattle inside now': last.inside.cattle, 'People inside now': last.inside.human }; },
  });

  // ---- Settings tab: the same two switches (kept in sync with the module card) ----
  const sec = document.createElement('div'); sec.id = 'farmSettings';
  sec.innerHTML = `<h2>🐄 Farm boundary</h2><p class="hint">Draw the boundary in <b>Modules → Farm boundary</b>. Each switch is independent.</p>
    <label class="chk"><input type="checkbox" id="gFarmCattle"> 🐄 Alert on cattle / livestock entering the boundary</label>
    <label class="chk"><input type="checkbox" id="gFarmHuman"> 🧍 Log people entering the boundary</label>`;
  $('gSound').closest('label').after(sec);
  const sync = () => { $('gFarmCattle').checked = m.cfg.cattleEntry !== false; $('gFarmHuman').checked = m.cfg.humanEntry !== false; const a = $('f_farm_cattleEntry'), b = $('f_farm_humanEntry'); if (a) a.checked = $('gFarmCattle').checked; if (b) b.checked = $('gFarmHuman').checked; };
  $('gFarmCattle').onchange = e => { m.cfg.cattleEntry = e.target.checked; m.save(); sync(); };
  $('gFarmHuman').onchange = e => { m.cfg.humanEntry = e.target.checked; m.save(); sync(); };
  document.addEventListener('change', e => { if (e.target.id === 'f_farm_cattleEntry' || e.target.id === 'f_farm_humanEntry') sync(); });
  sync();
})();
