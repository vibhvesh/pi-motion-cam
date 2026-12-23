/* Pi Motion Cam web — what is each person in the zone doing? (pure logic, no DOM, unit-tested in Node)
 *
 * Two inputs per person:
 *   feed(id, now, patch)   ~10x a second: a 16x16 grey patch of the person's region (from region(id)) -> stillness + repetition
 *   step(now, people)      every detection: [{ id, box: [x,y,w,h], kp: 17 keypoints | null, posture }] -> states + events
 * State names: working, walking, active, standing, sitting, sitting_idle, standing_idle, lying, sleeping.
 * Events: work_started, work_stopped, sitting_idle, standing_idle, lying_down, sleeping. */
'use strict';
const SPerson = (() => {
  const W = typeof SWork !== 'undefined' ? SWork : require('./workcycle.js'), P = typeof SPosture !== 'undefined' ? SPosture : require('./posture.js');
  const HZ = 10, SPAN = 12000, N = 16;
  const LABEL = { working: 'Working', walking: 'Walking / moving', active: 'Active', standing: 'Standing', sitting: 'Sitting', sitting_idle: 'Sitting idle', standing_idle: 'Standing idle', lying: 'Lying down', sleeping: 'Sleeping' };
  const SENS = { high: { strength: 0.4, rms: 2.5, mov: 0.025 }, medium: { strength: 0.5, rms: 3.5, mov: 0.04 }, low: { strength: 0.65, rms: 6, mov: 0.07 } };
  const spread = a => { if (a.length < 4) return 0; const s = [...a].sort((x, y) => x - y); return s[Math.floor(0.9 * (s.length - 1))] - s[Math.floor(0.1 * (s.length - 1))]; };

  // Work type from how the body moved during the last seconds (keypoints), or from how much of the region moved (no keypoints).
  function workType(poses, activeRows) {
    const J = poses.map(p => ({ ...P.joints(p.kp), kp: p.kp, h: p.box[3] })).filter(j => j.sh && j.hip);
    if (J.length >= 4) {
      const torso = J.map(j => Math.hypot(j.sh.x - j.hip.x, j.sh.y - j.hip.y)).sort((a, b) => a - b)[J.length >> 1] || 1;
      const lean = spread(J.map(j => Math.atan2(Math.abs(j.sh.x - j.hip.x), j.hip.y - j.sh.y) * 180 / Math.PI)), drop = spread(J.map(j => j.sh.y)) / torso;
      if (lean > 22 || drop > 0.45) return 'Bending / lifting work';
      const arm = [9, 10].map(i => { const w = J.filter(j => j.kp[i].s > 0.3); return w.length >= 4 ? Math.hypot(spread(w.map(j => j.kp[i].x - j.sh.x)), spread(w.map(j => j.kp[i].y - j.sh.y))) / torso : 0; });
      return Math.max(...arm) > 0.3 ? 'Repeated tool / arm work' : 'Hand / bench work';
    }
    return activeRows > 0.7 ? 'Bending / lifting work' : activeRows > 0.35 ? 'Repeated tool / arm work' : 'Hand / bench work';
  }

  function create(opt = {}) {
    const k = Object.assign({ idleSec: 20, sleepSec: 10, sensitivity: 'medium' }, opt), all = new Map(); let count = 0;
    const cx = b => b[0] + b[2] / 2, cy = b => b[1] + b[3] / 2;

    function region(id) { return all.get(id)?.region || null; }
    function reanchor(s, box, now) { s.region = [...box]; s.buf = []; s.moveT = now; }
    function follow(s, box, now) {   // the watched region is the union of recent boxes, so bending down does not shift it
      s.boxes.push([now, box]); while (s.boxes.length > 1 && now - s.boxes[0][0] > 6000) s.boxes.shift();
      const r = s.region; if (!r) return reanchor(s, box, now);
      if (Math.abs(cx(box) - cx(r)) > 0.45 * r[2] || Math.abs(cy(box) - cy(r)) > 0.45 * r[3]) { s.boxes = [[now, box]]; return reanchor(s, box, now); }
      const m = 0.12, x0 = Math.min(...s.boxes.map(b => b[1][0])), y0 = Math.min(...s.boxes.map(b => b[1][1])), x1 = Math.max(...s.boxes.map(b => b[1][0] + b[1][2])), y1 = Math.max(...s.boxes.map(b => b[1][1] + b[1][3]));
      const grow = x0 < r[0] - m * r[2] || y0 < r[1] - m * r[3] || x1 > r[0] + r[2] * (1 + m) || y1 > r[1] + r[3] * (1 + m), shrink = (x1 - x0) * (y1 - y0) < 0.45 * r[2] * r[3];
      if (grow || shrink) { s.region = [x0, y0, x1 - x0, y1 - y0]; s.buf = []; }
    }
    function feed(id, now, patch) {
      const s = all.get(id); if (!s) return;
      if (s.buf.length && now - s.buf.at(-1)[0] > 1500) s.buf = [];
      let m = 0; for (const v of patch) m += v; m /= patch.length; const p = Float32Array.from(patch, v => v - m);   // brightness changes are not movement
      s.buf.push([now, p]); while (now - s.buf[0][0] > SPAN) s.buf.shift();
    }
    function movement(s, now) {   // share of the region that changed, last 1.5 s
      const b = s.buf.filter(q => now - q[0] < 2100); if (b.length < 8) return null;
      let sum = 0, n = 0; for (let i = 5; i < b.length; i++) { let c = 0; for (let j = 0; j < N * N; j++) if (Math.abs(b[i][1][j] - b[i - 5][1][j]) > 9) c++; sum += c / (N * N); n++; }
      return sum / n;
    }
    function resample(buf) {   // uniform 10 Hz
      const out = []; let j = 0; for (let t = buf[0][0]; t <= buf.at(-1)[0]; t += 1000 / HZ) { while (j < buf.length - 1 && Math.abs(buf[j + 1][0] - t) <= Math.abs(buf[j][0] - t)) j++; out.push(buf[j][1]); }
      return out;
    }
    function activeRows(series) {   // how much of the height takes part in the movement (0..1)
      let rows = 0; for (let y = 0; y < N; y++) { let hot = 0; for (let x = 0; x < N; x++) { const i = y * N + x; let m = 0, v = 0; for (const p of series) m += p[i]; m /= series.length; for (const p of series) v += (p[i] - m) ** 2; if (Math.sqrt(v / series.length) > 8) hot++; } if (hot >= 2) rows++; }
      return rows / N;
    }

    function step(now, people) {
      const events = [], q = SENS[k.sensitivity] || SENS.medium, ids = new Set(people.map(p => p.id));
      for (const p of people) {
        let s = all.get(p.id);
        if (!s) {
          // the tracker lost this person for a moment and gave a new number: keep the timers
          const old = [...all.values()].find(o => !ids.has(o.id) && now - o.last < 12000 && Math.abs(cx(o.box) - cx(p.box)) < 0.5 * Math.max(o.box[2], p.box[2]) && Math.abs(cy(o.box) - cy(p.box)) < 0.5 * Math.max(o.box[3], p.box[3]));
          if (old) { all.delete(old.id); s = old; s.id = p.id; }
          else s = { id: p.id, no: ++count, first: now, buf: [], boxes: [], poses: [], votes: [], state: 'active', posture: 'unknown', stillSince: null, lyingSince: null, movingSince: null, workMs: 0, idleMs: 0, rates: [], work: null, told: {}, lastA: 0, last: now };
          all.set(p.id, s);
        }
        const dt = Math.min(3000, now - s.last); s.last = now; s.box = p.box; follow(s, p.box, now);
        if (p.kp) { s.poses.push({ t: now, kp: p.kp, box: p.box }); while (now - s.poses[0].t > 10000) s.poses.shift(); }
        s.votes.push([now, p.posture || 'unknown']); while (now - s.votes[0][0] > 3000) s.votes.shift();
        const n = {}; for (const [, v] of s.votes) if (v !== 'unknown') n[v] = (n[v] || 0) + 1;
        const best = Object.entries(n).sort((a, b) => b[1] - a[1])[0]; s.posture = best ? best[0] : 'unknown';
        s.lyingSince = s.posture === 'lying' ? s.lyingSince ?? now : null;

        // walking: the whole person travelled
        const was = s.boxes.find(b => now - b[0] < 2600)?.[1] || p.box, trav = Math.hypot(cx(p.box) - cx(was), (cy(p.box) - cy(was)) * 0.6) / Math.max(1, p.box[2]);
        s.walking = trav > 0.6 && s.posture !== 'lying' || now - s.moveT < 1200 && now - s.first > 1500 && s.stillSince === null;

        if (now - s.lastA >= 900) {
          s.lastA = now; const mv = movement(s, now); s.mov = mv ?? s.mov ?? 0;
          if (mv !== null) {
            if (mv >= q.mov) { s.movingSince ??= now; if (now - s.movingSince >= 900) s.stillSince = null; }   // one twitch does not reset the idle time
            else { s.movingSince = null; s.stillSince ??= now; }
          }
          if (s.walking) { s.stillSince = null; }
          let r = null;
          if (!s.walking && s.buf.length > 45 && s.stillSince === null) { const ser = resample(s.buf); r = W.periodicity(ser, 1 / HZ, { minStrength: q.strength }); if (r && (r.rms < q.rms || r.cycles < 3)) r = null; if (r) r.rows = activeRows(ser); }
          s.cand = r; s.rates.push(r ? r.rate : 0); if (s.rates.length > 4) s.rates.shift();
          const hit = s.rates.filter(Boolean), steady = hit.length >= 3 && Math.max(...hit) <= 1.35 * Math.min(...hit);
          if (r && (s.work || steady)) {
            const type = workType(s.poses, r.rows);
            if (!s.work) { s.work = { since: now, good: now, rate: r.rate, type, types: {}, actions: 0 }; events.push({ type: 'work_started', person: s }); }
            const w = s.work; w.rate = w.rate * 0.6 + r.rate * 0.4; w.good = now; w.types[type] = (w.types[type] || 0) + 1; w.type = Object.entries(w.types).sort((a, b) => b[1] - a[1])[0][0];
          }
          if (s.work && now - s.work.good > (s.stillSince !== null || s.walking ? 3000 : 7000)) { events.push({ type: 'work_stopped', person: s, work: s.work }); s.work = null; }
        }
        if (s.work) { s.workMs += dt; s.work.actions += s.work.rate / 60 * dt / 1000; }

        const still = s.stillSince !== null ? now - s.stillSince : 0, idle = still >= k.idleSec * 1000;
        s.idleNow = still; if (still > 3000) s.idleMs += dt;
        const lie = s.lyingSince !== null ? now - s.lyingSince : 0;
        s.state = lie > 1500 ? (Math.min(lie, still) >= k.sleepSec * 1000 ? 'sleeping' : 'lying') : s.work ? 'working' : s.walking ? 'walking'
          : s.posture === 'sitting' ? (idle ? 'sitting_idle' : 'sitting') : idle ? 'standing_idle' : still > 1500 ? 'standing' : 'active';
        // one event per episode; an episode ends when the person moves / gets up
        const once = (type, on) => { if (on && !s.told[type]) { s.told[type] = true; events.push({ type, person: s }); } };
        if (s.stillSince === null) s.told.sitting_idle = s.told.standing_idle = false;
        if (lie === 0 && s.posture !== 'unknown') s.told.lying_down = s.told.sleeping = false;
        once('lying_down', lie > 2500); once('sleeping', s.state === 'sleeping'); once('sitting_idle', s.state === 'sitting_idle'); once('standing_idle', s.state === 'standing_idle');
      }
      for (const [id, s] of all) if (now - s.last > 12000) { if (s.work) events.push({ type: 'work_stopped', person: s, work: s.work }); all.delete(id); }
      return { events, people: people.map(p => all.get(p.id)) };
    }
    return { region, feed, step, people: () => [...all.values()], set: o => Object.assign(k, o), clear: () => { all.clear(); count = 0; } };
  }
  const api = { create, workType, LABEL, HZ, N };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
