/* Pi Motion Cam web — core: shared state, settings, feature registry, small helpers. */
'use strict';
const SC = (() => {
  const VERSION = '15';
  const $ = id => document.getElementById(id);
  const LS = {
    get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
    set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { console.warn('storage', k, e); return false; } },
  };
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const G = Object.assign({ feature: 'farm', facing: 'environment', model: 'auto', conf: 0.4, night: 'auto', sound: true, tgOn: true, tgToken: '', tgChat: '', relayUrl: '' }, LS.get('sc_global', {}));
  const saveG = () => LS.set('sc_global', G);
  // picture state. Overlay and boxes use S.W x S.H (at most 960 wide); S.vx / S.vy scale them to source pixels.
  const S = {
    running: false, source: 'camera', video: null, stream: null, overlay: null, octx: null, W: 640, H: 480, vx: 1, vy: 1,
    dets: [], gray: null, SW: 240, SH: 180, dark: false, fps: 0, events: [], detErr: null, edit: null,
  };
  const status = t => { $('status').textContent = t; $('status').title = t; };
  function toast(msg, sev = 'info') {
    const t = document.createElement('div'); t.className = 'toast ' + sev; t.textContent = msg; $('toasts').appendChild(t);
    setTimeout(() => t.remove(), 4000); while ($('toasts').children.length > 3) $('toasts').firstChild.remove();
  }
  const geo = {
    toPx: pts => pts.map(([x, y]) => [x * S.W, y * S.H]),
    foot: b => [(b[0] + b[2] / 2) / S.W, (b[1] + b[3]) / S.H],
    src: b => [b[0] * S.vx, b[1] * S.vy, b[2] * S.vx, b[3] * S.vy], view: b => [b[0] / S.vx, b[1] / S.vy, b[2] / S.vx, b[3] / S.vy],
  };
  const FULL = [[0, 0], [1, 0], [1, 1], [0, 1.001]];   // no zone drawn = the whole picture

  // ---------- features (js/features/*.js): exactly one runs at a time ----------
  const features = [];
  function register(f) {
    f.cfg = Object.assign({}, f.defaults, LS.get('f15_' + f.id, {})); f.save = () => LS.set('f15_' + f.id, f.cfg);
    f.zones = () => f.cfg.zones?.length ? f.cfg.zones : [{ name: 'the picture', points: FULL, full: true }];
    f.emit = (type, msg, opt) => SEvents.emit(f, type, msg, opt); features.push(f); return f;
  }
  const active = () => features.find(f => f.id === G.feature) || features[0];
  return { VERSION, $, LS, esc, G, saveG, S, status, toast, geo, features, register, active };
})();
const UI = {};
