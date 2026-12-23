/* Feature 2 · Theft watch — lock every item in the picture, keep a screenshot of each, alert when one moves, disappears or a new one
 * appears. Item finding and comparing: js/logic/itemlock.js */
'use strict';
(() => {
  const { S, esc } = SC, D = SDraw, ALIVE = ['person', ...SFarmLogic.CATTLE, ...SFarmLogic.ANIMALS];
  const THR = { high: { thr: 0.78, moveTol: 0.2 }, medium: { thr: 0.65, moveTol: 0.35 }, low: { thr: 0.5, moveTol: 0.6 } };
  const NAME = 0.55;   // less sure than this about what it is: lock it as "Unknown 1" instead of guessing a name
  const STATE = { ok: '✅ in place', moved: '⚠️ moved', missing: '❌ missing', covered: '🙈 hidden by a person' };
  let lock = null, shots = new Map(), phase = 'off', learn = [], next = 0, news = [], last = null, scale = 1, baseline = null, version = 0, drawn = -1, keep = [];

  function gray() {   // grey copy of the frozen picture, at most 640 wide
    const w = Math.min(640, S.vw), h = Math.round(w * S.vh / S.vw), c = gray.c ||= document.createElement('canvas'), x = gray.x ||= c.getContext('2d', { willReadFrequently: true });
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; } x.drawImage(S.shot, 0, 0, w, h); const d = x.getImageData(0, 0, w, h).data, g = new Uint8Array(w * h);
    for (let i = 0, p = 0; i < g.length; i++, p += 4) g[i] = (d[p] * 77 + d[p + 1] * 150 + d[p + 2] * 29) >> 8; scale = w / S.W; return { g, w, h };
  }
  const toG = b => b.map(v => v * scale), toS = b => b.map(v => v / scale);

  const F = SC.register({
    id: 'theft', name: 'Theft', icon: '🔒', sub: 'Lock every item, alert if one moves',
    defaults: { auto: true, every: 10, sens: 'medium', small: true },
    types: { locked: 'Items locked', moved: 'Item moved', missing: 'Item missing', added: 'New item', scene: 'Everything changed' },
    start() { this.clear(); keep = []; if (this.cfg.auto) this.arm(); },
    clear() { lock = null; shots.clear(); phase = 'off'; learn = []; news = []; last = null; baseline = null; version++; },
    arm() { keep = lock ? lock.items.filter(i => i.kind === 'manual') : keep; const k = keep; this.clear(); keep = k; phase = 'learning'; },
    unlock() { this.clear(); keep = []; },
    items: () => lock ? lock.items.map(i => ({ ...i, box: toS(i.box), to: i.to ? toS(i.to) : null })) : [],
    async learnTick(dets, alive) {
      learn.push(dets); if (learn.length < 3) return;
      // named items: seen in at least 2 of 3 looks, plus a closer look at four overlapping parts of the picture for small ones
      const named = [], add = (d, need) => { if (ALIVE.includes(d.cls) || d.box[2] * d.box[3] > 0.5 * S.W * S.H) return; if (need && learn.filter(l => l.some(o => STracker.same(o.cls, d.cls) && STracker.iou(o.box, d.box) > 0.5)).length < 2) return; if (!named.some(o => STracker.iou(o.box, d.box) > 0.45)) named.push(d); };
      for (const d of learn.flat().sort((a, b) => b.score - a.score)) add(d, true);
      for (const [x, y] of [[0, 0], [0.4, 0], [0, 0.4], [0.4, 0.4]]) {
        const t = [x * S.vw, y * S.vh, 0.6 * S.vw, 0.6 * S.vh], edge = b => b[0] < t[0] + 4 && x > 0 || b[1] < t[1] + 4 && y > 0 || b[0] + b[2] > t[0] + t[2] - 4 && x === 0 || b[1] + b[3] > t[1] + t[3] - 4 && y === 0;
        for (const d of await SEngine.detect(S.shot, t, 0.5)) if (!edge(d.box)) add({ ...d, box: SC.geo.view(d.box) });
        if (!alive()) return;
      }
      const { g, w, h } = gray(), living = learn.flat().filter(d => ALIVE.includes(d.cls)).map(d => toG(d.box));
      lock = SItemLock.create({ ...THR[this.cfg.sens], cap: this.cfg.small ? 40 : 0 }); lock.lock(g, w, h, named.map(d => ({ label: d.score >= NAME ? d.cls : null, box: toG(d.box) })), living, keep);
      const items = this.items(); for (const i of items) shots.set(i.id, SEvents.url(SEvents.crop(i.box), 200, 0.8));
      phase = 'locked'; next = performance.now() + this.cfg.every * 1000; version++; baseline = SEvents.url(SEvents.marked(), 960, 0.85);
      this.emit('locked', items.length ? `Locked ${items.length} item${items.length > 1 ? 's' : ''}: ${items.map(i => i.label).join(', ')}` : 'Nothing found to lock. Use "Box an item" to add things yourself.', {});
    },
    async onDetect({ now, dets, alive }) {
      if (phase === 'learning') return this.learnTick(dets, alive);
      if (phase !== 'locked' || now < next) return;
      lock.set(THR[this.cfg.sens]); const { g } = gray(), people = dets.filter(d => ALIVE.includes(d.cls)).map(d => toG(d.box));
      const r = lock.check(g, { people, dets: dets.filter(d => !ALIVE.includes(d.cls) && d.score > 0.45).map(d => ({ label: d.cls, box: toG(d.box) })) });
      last = { t: Date.now(), ok: r.ok, covered: r.covered }; next = now + (r.recheck ? 1200 : this.cfg.every * 1000); version++;
      if (r.shifted) this.emit('scene', `${r.changed} of ${r.judged} items look different at once. The camera was moved, the light changed a lot, or items were taken. Check, then lock again.`, { sev: 'alert' });
      for (const m of r.moved) this.emit('moved', `${m.item.label} moved`, { sev: 'alert', crop: shots.get(m.item.id), data: { item: m.item.label } });
      for (const m of r.missing) this.emit('missing', `${m.item.label} is missing`, { sev: 'alert', crop: shots.get(m.item.id), data: { item: m.item.label } });
      for (const a of r.added) { const box = toS(a.box); news.push({ box, label: a.label }); this.emit('added', `New item in the picture: ${a.label}`, { sev: 'alert', crop: SEvents.crop(box) }); }
    },
    addBox(box) {
      SPipe.snap(); const { g, w, h } = gray(); if (!lock) { lock = SItemLock.create({ ...THR[this.cfg.sens], cap: 0 }); lock.lock(g, w, h); phase = 'locked'; next = performance.now() + this.cfg.every * 1000; }
      const it = lock.add(g, toG(box)); shots.set(it.id, SEvents.url(SEvents.crop(box), 200, 0.8)); version++; SC.toast(it.label + ' locked'); UI.refresh();
    },
    draw(c) {
      if (phase === 'learning') { D.tag(c, 'Finding every item…', 8, 8, D.AMBER); return; }
      for (const i of this.items()) {
        const bad = i.state === 'moved' || i.state === 'missing', col = bad ? D.RED : i.kind === 'named' ? D.GREEN : D.AMBER;
        D.box(c, i.box, col, i.label + (bad ? ' ' + i.state.toUpperCase() : ''), { dash: i.state === 'moved' || i.state === 'covered', thick: bad ? 1.8 : 1 }); if (i.state === 'moved' && i.to) D.box(c, i.to, D.RED, i.label + ' is here', { thick: 1.8 });
      }
      for (const n of news) D.box(c, n.box, D.RED, 'NEW: ' + n.label, { thick: 1.8 });
    },
    panel(el) {
      drawn = -1;
      el.innerHTML = `<div class="row"><button data-lock class="primary">🔒 Lock items now</button><button data-box>✏️ Box an item</button><button data-off>🔓 Unlock</button></div><p class="hint">If something was not found, press <b>Box an item</b> and drag a box around it.</p>
        <p data-state class="state"></p><div class="items" data-items></div><details data-base hidden><summary>Full picture at the time of locking</summary><img alt="Picture at the time of locking"></details>
        <h3>Settings</h3>` + UI.checks(this, [['auto', 'Lock automatically when the picture starts'], ['small', 'Also lock small and unknown items']]) + UI.slider(this, 'every', 'Compare every', 3, 120, 1, 's') +
        UI.select(this, 'sens', 'Sensitivity', [['high', 'High: small shifts count'], ['medium', 'Medium'], ['low', 'Low: only clear changes']]);
      UI.bind(this, el); const need = () => S.running || (SC.toast('Start the camera, a video or a stream first', 'warning'), false);
      el.querySelector('[data-lock]').onclick = () => { if (need()) { this.arm(); UI.refresh(); } }; el.querySelector('[data-off]').onclick = () => { this.unlock(); UI.refresh(); };
      el.querySelector('[data-box]').onclick = () => { if (need()) SDraw.edit('box', b => this.addBox(b)); };
      el.querySelector('[data-items]').addEventListener('change', e => { const id = e.target.dataset.name; if (id) lock.rename(id, e.target.value.trim() || 'Item'); });
      el.querySelector('[data-items]').addEventListener('click', e => { const id = e.target.dataset.del; if (id) { lock.remove(id); shots.delete(id); version++; UI.refresh(); } });
    },
    refresh(el) {
      const items = this.items(), bad = items.filter(i => i.state === 'moved' || i.state === 'missing').length;
      el.querySelector('[data-state]').textContent = phase === 'off' ? '🔓 Not locked' : phase === 'learning' ? '⏳ Finding every item…' : `🔒 ${items.length} items locked${bad ? `, ${bad} moved or missing` : ''}${last ? '. Last check ' + new Date(last.t).toLocaleTimeString() : ''}`;
      if (drawn === version) return; drawn = version;   // rebuild only on a change, so typing a name is never interrupted
      el.querySelector('[data-items]').innerHTML = items.map(i => `<figure class="${i.state}"><img src="${shots.get(i.id) || ''}" alt="${esc(i.label)}"><input value="${esc(i.label)}" data-name="${i.id}" aria-label="Item name"><figcaption>${STATE[i.state]}</figcaption><button data-del="${i.id}" aria-label="Remove ${esc(i.label)}">✕</button></figure>`).join('');
      const b = el.querySelector('[data-base]'); b.hidden = !baseline; if (baseline) b.querySelector('img').src = baseline;
    },
  });
  F.phase = () => phase;
})();
