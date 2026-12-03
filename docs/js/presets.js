/* Pi Motion Cam web — package / preset picker (own module). One choice switches on the right modules with sensible settings
 * and hides the rest, so a new user does not have to understand 16 modules. "All modules" restores the full list. */
(() => {
  const { $, esc, S, G, modules } = SC;
  const PRESETS = {
    farm: { name: '🐄 Farm monitor', desc: 'Watch a farm: draw the boundary (cattle entry = alert, people entry = log), lock the position of tractors / equipment, and see whether work is being done (people + repeated actions per minute).',
      on: { farm: { cattleEntry: true, humanEntry: true }, equipment: { autoLock: true }, work: {}, tamper: {} }, hint: 'Next: ▶ Start camera (or 📁 Test with file), then open 🐄 Farm boundary and tap ➕ Draw zone around your field.' },
    home: { name: '🏠 Home / property security', desc: 'Restricted area, locked-state (nothing in the scene may move), loitering, motion snapshots and camera tamper.',
      on: { zone: {}, locked: { autoLock: true }, loiter: {}, motion: {}, tamper: {} }, hint: 'Draw the restricted zone under 🔒 / ⛔ cards.' },
    shop: { name: '🏬 Shop / public place', desc: 'People in/out counter, crowd count (with your corrections), loitering, falls and fights.',
      on: { counter: {}, occupancy: {}, loiter: {}, fall: {}, fight: {}, tamper: {} }, hint: 'Use "Correct count" in the crowd card to teach it the real number.' },
    traffic: { name: '🚗 Traffic & gate', desc: 'Vehicle counting across a line (one way or both) and number plates.',
      on: { vehicle: {}, plates: {}, tamper: {} }, hint: 'Draw the counting line in the 🚗 Vehicle log card.' },
    all: { name: '🧩 All modules (advanced)', desc: 'Every module, set up one by one.', on: null, hint: '' },
  };
  const bar = document.createElement('div'); bar.id = 'presetBar'; bar.className = 'card presetbar';
  bar.innerHTML = `<label>📦 Package <select id="presetSel">${Object.entries(PRESETS).map(([k, p]) => `<option value="${k}">${p.name}</option>`).join('')}</select></label>
    <p class="hint" id="presetDesc"></p><div id="pkgSummary" class="pkg"></div>`;
  const tab = $('tabModules'); tab.insertBefore(bar, tab.firstChild);

  function showCards(p) {
    for (const m of modules) { const el = $('mod_' + m.id); if (el) el.hidden = !!p.on && !(m.id in p.on); }
    tab.querySelectorAll('p.hint').forEach(h => { if (h.dataset.all) h.hidden = !!p.on; });
  }
  function apply(key, fromUser) {
    const p = PRESETS[key] || PRESETS.all; G.preset = key; SC.saveG(); $('presetSel').value = key;
    if (p.on && fromUser) for (const m of modules) {
      const on = m.id in p.on; Object.assign(m.cfg, on ? p.on[m.id] : {}); m.cfg.enabled = on; m.save();
      const cb = $('en_' + m.id); if (cb) { cb.checked = on; $('mod_' + m.id).classList.toggle('on', on); }
      if (on) m.onEnable?.();
    }
    $('presetDesc').innerHTML = esc(p.desc) + (p.hint ? `<br><b>${esc(p.hint)}</b>` : '');
    showCards(p); summary();
    if (p.on && fromUser) { const first = Object.keys(p.on)[0], c = $('mod_' + first); if (c) c.open = true; SC.toast(`${p.name} is on`); }
  }
  function summary() {
    const p = PRESETS[G.preset] || PRESETS.all, el = $('pkgSummary');
    if (!p.on) { el.innerHTML = ''; return; }
    el.innerHTML = Object.keys(p.on).map(id => { const m = modules.find(x => x.id === id); if (!m) return ''; const st = m.stats ? Object.entries(m.stats()) : [];
      return `<div><b>${m.icon} ${esc(m.name)}</b> ${st.slice(0, 4).map(([k, v]) => `<span>${esc(k)}: <b>${esc(v)}</b></span>`).join('')}</div>`; }).join('');
  }
  $('presetSel').onchange = e => apply(e.target.value, true);
  tab.querySelectorAll('p.hint').forEach(h => { h.dataset.all = '1'; });
  setInterval(summary, 1000);
  apply(G.preset && PRESETS[G.preset] ? G.preset : 'all', false);
  UI.presets = PRESETS;
})();
