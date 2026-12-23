/* Dashboard: switch the four features on and off, and their settings. */
'use strict';
(() => {
  const SENS = [['high', 'High'], ['medium', 'Medium'], ['low', 'Low']];
  const FORM = {
    farm: ['Cattle, other animals and people entering a zone.', [['alert_cattle', 'Alert for cattle'], ['alert_animal', 'Alert for other animals'], ['alert_human', 'Alert for people']]],
    theft: ['Locks every item in the picture and alerts when one moves, disappears or a new one appears.', [['auto_lock', 'Lock when the camera starts'], ['small_items', 'Also lock small and unknown items'], ['interval_seconds', 'Compare every (seconds)', 'number'], ['sensitivity', 'Sensitivity', SENS]]],
    work: ['Repeated work and its type, sitting, sleeping, idle time.', [['idle_seconds', 'Idle after (seconds)', 'number'], ['sleep_seconds', 'Sleeping after lying still for (seconds)', 'number'], ['sensitivity', 'Repeated-work sensitivity', SENS], ['alert_idle', 'Alert when someone is idle'], ['alert_sleep', 'Alert when someone lies down or sleeps']]],
    plates: ['Reads number plates. Every vehicle gets a marked photo, also when the plate is not found.', [['min_vehicle_percent', 'Ignore vehicles narrower than (% of the picture)', 'number'], ['indian_only', 'Accept only Indian plates'], ['watchlist', 'Alert for these plates (with commas)', 'text']]],
  };
  const ALL = [['telegram', 'Send Telegram messages'], ['active_hours', 'Active hours (empty = always, or 22:00-06:00)', 'text']];
  const field = ([k, label, type], v) => !type ? `<label class="chk"><input type="checkbox" data-k="${k}" ${v ?? true ? 'checked' : ''}> ${label}</label>`
    : `<label>${label} ${Array.isArray(type) ? `<select data-k="${k}">${type.map(([a, b]) => `<option value="${a}" ${a === v ? 'selected' : ''}>${b}</option>`).join('')}</select>` : `<input type="${type}" data-k="${k}" value="${esc(Array.isArray(v) ? v.join(', ') : v ?? '')}">`}</label>`;
  loaders.features = async () => {
    const mods = (await api('/api/config')).modules || {}; $('featList').innerHTML = '';
    for (const [name, [text, fields]] of Object.entries(FORM)) {
      const c = mods[name] || {}, d = document.createElement('div'); d.className = 'card feature'; d.dataset.f = name;
      d.innerHTML = `<h3><label class="chk"><input type="checkbox" data-on ${c.enabled ? 'checked' : ''}> ${FEATURES[name]}</label></h3><p class="hint">${text}</p><details><summary>Settings</summary>${[...fields, ...ALL].map(f => field(f, c[f[0]])).join('')}<button class="primary" data-save>Save</button></details>`;
      d.querySelector('[data-on]').onchange = e => attempt(() => saveCfg('modules.' + name, { enabled: e.target.checked }), FEATURES[name] + (e.target.checked ? ' is on' : ' is off'));
      d.querySelector('[data-save]').onclick = () => attempt(async () => {
        const v = {}; d.querySelectorAll('[data-k]').forEach(i => { v[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.type === 'number' ? +i.value : i.value.trim(); });
        if ('watchlist' in v) { await api('/api/plates/watchlist', { json: { watchlist: v.watchlist } }); delete v.watchlist; } await saveCfg('modules.' + name, v);
      }, 'Saved');
      $('featList').appendChild(d);
    }
  };
})();
