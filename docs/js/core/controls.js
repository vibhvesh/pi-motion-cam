/* Pi Motion Cam web — small building blocks for the feature panels: zones, switches, sliders, selects. */
'use strict';
(() => {
  const { esc, S } = SC;
  UI.zoneHTML = (f, hint) => `<div data-zones></div><p class="hint">${hint}</p>`;
  UI.checks = (f, list) => list.map(([k, l]) => `<label class="chk"><input type="checkbox" data-k="${k}" ${f.cfg[k] ? 'checked' : ''}>${esc(l)}</label>`).join('');
  UI.slider = (f, k, l, min, max, step, unit) => `<label>${esc(l)} <b><output>${f.cfg[k]}</output> ${esc(unit)}</b><input type="range" data-k="${k}" min="${min}" max="${max}" step="${step}" value="${f.cfg[k]}"></label>`;
  UI.select = (f, k, l, opts) => `<label>${esc(l)}<select data-k="${k}">${opts.map(([v, t]) => `<option value="${v}" ${f.cfg[k] === v ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></label>`;
  function zones(f, el) {
    const z = f.cfg.zones; el.innerHTML = `<div class="row"><button data-draw class="primary">✏️ Draw a zone</button>${z.length ? '<button data-wipe>Clear zones</button>' : ''}</div>` + (z.length ? `<div class="chips">${z.map((q, i) => `<span class="chip">${esc(q.name)}<button data-del="${i}" aria-label="Delete ${esc(q.name)}">✕</button></span>`).join('')}</div>` : '');
    const changed = () => { f.save(); zones(f, el); if (S.running) f.start?.(performance.now()); SDraw.paint(); };
    el.querySelector('[data-draw]').onclick = () => SDraw.edit('zone', pts => { let n = 1; while (z.some(q => q.name === 'Zone ' + n)) n++; z.push({ name: 'Zone ' + n, points: pts }); changed(); });
    el.querySelector('[data-wipe]')?.addEventListener('click', () => { z.length = 0; changed(); });
    el.querySelectorAll('[data-del]').forEach(b => b.onclick = () => { z.splice(+b.dataset.del, 1); changed(); });
  }
  UI.bind = (f, el) => {
    const zs = el.querySelector('[data-zones]'); if (zs) zones(f, zs);
    el.querySelectorAll('[data-k]').forEach(i => i.addEventListener(i.type === 'range' ? 'input' : 'change', () => { f.cfg[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.type === 'range' ? +i.value : i.value; f.save(); const o = i.parentNode.querySelector('output'); if (o) o.textContent = i.value; }));
  };
})();
