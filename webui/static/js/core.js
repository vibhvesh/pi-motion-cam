/* Dashboard: helpers, tabs, API calls. The other files add one page each. */
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const FEATURES = { farm: '🐄 Farm', theft: '🔒 Theft', work: '🧍 Person & work', plates: '🚗 Car plates' };
function toast(m, err) { const t = document.createElement('div'); t.className = 'toast' + (err ? ' err' : ''); t.textContent = m; $('toasts').appendChild(t); setTimeout(() => t.remove(), 4000); }
async function api(url, opt = {}) {
  if (opt.json !== undefined) { opt.body = JSON.stringify(opt.json); opt.headers = { 'Content-Type': 'application/json' }; opt.method ||= 'POST'; }
  const r = await fetch(url, opt); if (r.status === 401) { location.href = '/login'; throw new Error('login'); }
  const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || j.output || r.statusText); return j;
}
const saveCfg = (path, value, extra = {}) => api('/api/config', { method: 'PUT', json: { path, value, ...extra } });
const attempt = async (fn, ok) => { try { await fn(); if (ok) toast(ok); } catch (e) { toast(e.message, 1); } };
const loaders = {};   // page name -> function that fills it
document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => {
  document.querySelectorAll('#tabs button').forEach(x => x.classList.toggle('on', x === b)); document.querySelectorAll('.tab').forEach(s => s.hidden = s.id !== 't_' + b.dataset.t);
  $('live').src = b.dataset.t === 'live' ? '/stream.mjpg' : ''; loaders[b.dataset.t]?.();
});
const eventRow = (e, base) => `<div class="ev ${esc(e.severity)}">${e.snapshot ? `<a href="${base}${encodeURIComponent(e.snapshot)}" target="_blank"><img loading="lazy" src="${base}${encodeURIComponent(e.snapshot)}" alt="Event photo"></a>` : ''}${e.crop ? `<img class="crop" loading="lazy" src="${base}${encodeURIComponent(e.crop)}" alt="Close-up">` : ''}<div><b>${esc(e.message)}</b><br><span class="hint">${esc(FEATURES[e.module] || e.module)} · ${esc(e.timestamp)}</span></div></div>`;
