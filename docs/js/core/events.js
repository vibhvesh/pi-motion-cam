/* Pi Motion Cam web — events: marked pictures, log, sound / vibration, Telegram. */
'use strict';
const SEvents = (() => {
  const { S, G } = SC, sent = {};
  const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; };
  const url = (c, w, q = 0.7) => { const s = Math.min(1, w / c.width), t = canvas(c.width * s, c.height * s); t.getContext('2d').drawImage(c, 0, 0, t.width, t.height); return t.toDataURL('image/jpeg', q); };
  function stamp(c) { const x = c.getContext('2d'), fs = Math.max(12, c.width / 60), t = new Date().toLocaleString(); x.font = `${fs}px system-ui`; const w = x.measureText(t).width + 12; x.fillStyle = 'rgba(0,0,0,.6)'; x.fillRect(c.width - w, 0, w, fs + 8); x.fillStyle = '#fff'; x.fillText(t, c.width - w + 6, fs + 1); return c; }
  function frame() { const c = canvas(S.W, S.H); c.getContext('2d').drawImage(S.shot, 0, 0, c.width, c.height); return c; }   // the clean picture that was analysed
  function marked() { SDraw.paint(); const c = frame(); c.getContext('2d').drawImage(S.overlay, 0, 0, c.width, c.height); return stamp(c); }   // with every box and label
  function crop([x, y, w, h], pad = 0.15, src = S.shot) {   // cut-out in full source resolution
    const [sx, sy, sw, sh] = SC.geo.src([x - w * pad, y - h * pad, w * (1 + 2 * pad), h * (1 + 2 * pad)]), c = canvas(Math.min(480, sw), Math.min(480, sw) * sh / sw);
    c.getContext('2d').drawImage(src, sx, sy, sw, sh, 0, 0, c.width, c.height); return c;
  }
  // opt: { sev: info | warning | alert, photo: canvas (default: marked frame), crop: canvas | dataURL, data: {...} }
  function emit(f, type, msg, opt = {}) {
    const pic = opt.photo || marked(), ev = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), t: Date.now(), f: f.id, type, msg, sev: opt.sev || 'info', src: S.source, thumb: url(pic, 240), crop: opt.crop ? (typeof opt.crop === 'string' ? opt.crop : url(opt.crop, 240, 0.8)) : null, data: opt.data || null };
    S.events.push(ev); SStore.put(ev, url(pic, 960, 0.8)); SC.toast(f.icon + ' ' + msg, ev.sev);
    if (ev.sev === 'alert') { if (G.sound) beep(); navigator.vibrate?.(200); }
    const key = f.id + type;
    if (ev.sev !== 'info' && G.tgOn && G.tgToken && G.tgChat && !S.source.startsWith('file:') && Date.now() - (sent[key] || 0) > 15000) { sent[key] = Date.now(); pic.toBlob(b => telegram(`${f.icon} ${f.name}: ${msg}\n${new Date().toLocaleString()}`, b), 'image/jpeg', 0.85); }
    UI.onEvent?.(ev); return ev;
  }
  let actx = null;
  function beep() { try { actx ||= new AudioContext(); const o = actx.createOscillator(), g = actx.createGain(); o.frequency.value = 880; g.gain.value = 0.08; o.connect(g); g.connect(actx.destination); o.start(); o.stop(actx.currentTime + 0.25); } catch { } }
  async function telegram(text, blob) {
    const fd = new FormData(); fd.append('chat_id', G.tgChat); if (blob) { fd.append('photo', blob, 'event.jpg'); fd.append('caption', text.slice(0, 1024)); } else fd.append('text', text);
    try { const j = await (await fetch(`https://api.telegram.org/bot${G.tgToken}/${blob ? 'sendPhoto' : 'sendMessage'}`, { method: 'POST', body: fd })).json(); if (!j.ok) throw new Error(j.description); return true; }
    catch (e) { SC.toast('Telegram: ' + e.message, 'warning'); return false; }
  }
  return { emit, frame, marked, crop, url, stamp, canvas, telegram };
})();
