/* Feature 3 · Person & work — people in a zone: repeated work with its type and rate, sitting, sleeping, idle time.
 * Rules: js/logic/posture.js (body position), js/logic/personstate.js (activity and timers), js/logic/workcycle.js (repetition) */
'use strict';
(() => {
  const { S, esc } = SC, D = SDraw, P = SPerson, N = P.N;
  const COLOR = { working: D.GREEN, walking: D.BLUE, active: D.BLUE, standing: D.BLUE, sitting: D.AMBER, sitting_idle: D.RED, standing_idle: D.RED, lying: D.RED, sleeping: D.RED };
  let eng = P.create(), live = [], turn = 0;
  const dur = ms => { const s = Math.round(ms / 1000); return s < 60 ? s + ' s' : Math.floor(s / 60) + ' min ' + s % 60 + ' s'; };
  const doing = s => s.state === 'working' ? `${s.work.type}, about ${Math.round(s.work.rate)} per minute` : P.LABEL[s.state];

  function patch([x, y, w, h]) {   // 16x16 average-grey patch of the person's region from the small picture
    const k = S.SW / S.W, x0 = x * k, y0 = y * k, dx = w * k / N, dy = h * k / N, out = new Float32Array(N * N), g = S.gray;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const xa = Math.max(0, Math.floor(x0 + i * dx)), xb = Math.min(S.SW, Math.max(xa + 1, Math.floor(x0 + (i + 1) * dx))), ya = Math.max(0, Math.floor(y0 + j * dy)), yb = Math.min(S.SH, Math.max(ya + 1, Math.floor(y0 + (j + 1) * dy)));
      let s = 0, n = 0; for (let b = ya; b < yb; b++) for (let a = xa; a < xb; a++) { s += g[b * S.SW + a]; n++; } out[j * N + i] = n ? s / n : 0;
    }
    return out;
  }
  SC.register({
    id: 'work', name: 'Person & work', icon: '🧍', sub: 'Work type, idle, sitting, sleeping',
    defaults: { zones: [], idleSec: 20, sleepSec: 10, sensitivity: 'medium', alertIdle: true, alertSleep: true },
    types: { work_started: 'Work started', work_stopped: 'Work stopped', sitting_idle: 'Sitting idle', standing_idle: 'Standing idle', lying_down: 'Lying down', sleeping: 'Sleeping' },
    confOf: (cls, c) => cls === 'person' ? Math.min(c, 0.35) : 2,   // people only
    start() { eng = P.create(this.cfg); live = []; },
    finish() { live = []; },
    onFrame(now) { for (const s of eng.people()) if (now - s.last < 2500) { const r = eng.region(s.id); if (r) eng.feed(s.id, now, patch(r)); } },
    async onDetect({ now, tracks, alive }) {
      const zones = this.zones(), inZone = b => { const f = SC.geo.foot(b), m = [f[0], f[1] - b[3] / S.H * 0.35]; return zones.some(z => SFarmLogic.inPoly(f, z.points) || SFarmLogic.inPoly(m, z.points)); };
      const ppl = tracks.filter(t => t.hits > 1 && t.box[3] > S.H * 0.08 && inZone(t.box)).sort((a, b) => b.box[2] * b.box[3] - a.box[2] * a.box[3]);
      // body pose for at most 3 people per round; with more people they take turns
      const pick = ppl.length <= 3 ? ppl : Array.from({ length: 3 }, (_, i) => ppl[(turn + i) % ppl.length]); turn += 3; const kps = new Map();
      for (const t of pick) { const kp = (await SEngine.pose(S.shot, SC.geo.src(t.box))).map(k => ({ x: k.x / S.vx, y: k.y / S.vy, s: k.s })); if (!alive()) return; kps.set(t.id, kp); t.flags.kp = kp; t.flags.kpT = now; }
      eng.set({ idleSec: this.cfg.idleSec, sleepSec: this.cfg.sleepSec, sensitivity: this.cfg.sensitivity });
      const r = eng.step(now, ppl.map(t => { const kp = kps.get(t.id) || null; return { id: t.id, box: t.box, kp, posture: kp ? SPosture.classify(kp, t.box, S.H).posture : 'unknown' }; }));
      live = r.people;
      for (const { type, person: s, work } of r.events) {
        const who = 'Person ' + s.no, c = this.cfg;
        const [msg, sev] = { work_started: () => [`${who} started repeated work: ${doing({ ...s, state: 'working' })}`, 'info'], work_stopped: () => [`${who} stopped working after ${dur(work.good - work.since)}: ${work.type}, about ${Math.round(work.actions)} repeats`, 'info'],
          sitting_idle: () => [`${who} is sitting idle for ${dur(s.idleNow)}`, c.alertIdle ? 'alert' : 'info'], standing_idle: () => [`${who} is standing idle for ${dur(s.idleNow)}`, c.alertIdle ? 'warning' : 'info'],
          lying_down: () => [`${who} is lying down`, c.alertSleep ? 'warning' : 'info'], sleeping: () => [`${who} is sleeping (lying still for ${dur(s.idleNow)})`, c.alertSleep ? 'alert' : 'info'] }[type]();
        this.emit(type, msg, { sev, crop: SEvents.crop(s.box), data: { person: s.no, state: s.state, work: (work || s.work)?.type || null, rate: s.work ? Math.round(s.work.rate) : null } });
      }
    },
    people: () => live, engine: () => eng,
    draw(c) {
      const now = performance.now(); for (const z of this.zones()) D.zone(c, z, D.BLUE, `${z.name}: ${live.length} ${live.length === 1 ? 'person' : 'people'}`);
      for (const s of live) {
        if (now - s.last > 2500) continue; const t = SPipe.tracker.tracks.get(s.id); if (t?.flags.kp && now - t.flags.kpT < 1500) D.skeleton(c, t.flags.kp);
        D.box(c, s.box, COLOR[s.state], `${s.no}: ${P.LABEL[s.state]}${s.idleNow > 3000 && s.state !== 'working' ? ' ' + dur(s.idleNow) : ''}`, { thick: 1.4 });
        if (s.state === 'working') D.tag(c, doing(s), s.box[0], s.box[1] + s.box[3] - D.fs() - 7, D.GREEN);
      }
    },
    panel(el) {
      el.innerHTML = UI.zoneHTML(this, 'Draw the work area. Without a zone the whole picture is watched.') + '<div class="people" data-people></div><h3>Settings</h3>' + UI.slider(this, 'idleSec', 'Idle after', 5, 300, 5, 's') + UI.slider(this, 'sleepSec', 'Sleeping after lying still for', 5, 120, 5, 's') +
        UI.select(this, 'sensitivity', 'Repeated-work sensitivity', [['high', 'High: small, slow movements'], ['medium', 'Medium'], ['low', 'Low: only clear movements']]) + UI.checks(this, [['alertIdle', 'Alert when someone is idle'], ['alertSleep', 'Alert when someone lies down or sleeps']]);
      UI.bind(this, el);
    },
    refresh(el) {
      el.querySelector('[data-people]').innerHTML = live.map(s => `<div class="person ${s.state}"><b>Person ${s.no}</b><strong>${esc(P.LABEL[s.state])}</strong><span>${s.state === 'working' ? esc(doing(s)) : s.idleNow > 3000 ? 'Still for ' + dur(s.idleNow) : 'Moving'}</span><i>Worked ${dur(s.workMs)} · idle ${dur(s.idleMs)} in total</i></div>`).join('') || '<p class="hint">Nobody in the zone.</p>';
    },
  });
})();
