/* Dashboard: event list with photos. */
'use strict';
(() => {
  async function load() {
    const q = new URLSearchParams({ module: $('evMod').value, severity: $('evSev').value, q: $('evQ').value }); if ($('evDate').value) q.set('date', $('evDate').value);
    const j = await api('/api/events?' + q), days = [...new Set([j.date, ...j.dates])]; $('evDate').innerHTML = days.map(d => `<option ${d === j.date ? 'selected' : ''}>${d}</option>`).join(''); $('evCsv').href = '/api/events.csv?date=' + j.date;
    $('evList').innerHTML = j.rows.slice(0, 200).map(e => eventRow(e, '/captures/')).join('') || '<p class="hint">No events.</p>';
  }
  loaders.events = load; for (const i of ['evDate', 'evMod', 'evSev', 'evQ']) $(i).onchange = load;
})();
