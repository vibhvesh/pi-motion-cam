/* Pi dashboard — crowd count correction (own module). Shows raw + corrected people count from the occupancy module and lets the
 * user type the real number; POST /api/occupancy/correct stores it (occupancy_corrections.json) and the module re-learns. */
(() => {
  const box = document.createElement('div'); box.className = 'card'; box.id = 'occBox'; box.hidden = true;
  box.innerHTML = `<h3>👥 Crowd count</h3><div class="hint" id="occNums"></div>
    <div class="row"><input id="occActual" type="number" min="0" max="999" inputmode="numeric" placeholder="Actual number of people"><button id="occSave" class="primary">✔ Correct count</button></div><div class="hint" id="occMsg"></div>`;
  document.getElementById('t_live').appendChild(box);
  const $ = id => document.getElementById(id);
  async function poll() {
    try {
      const s = await (await fetch('/api/status')).json(), o = (s.camera?.counts || {}).occupancy;
      box.hidden = !o;
      if (o) $('occNums').innerHTML = `Raw <b>${o.raw}</b> · corrected <b>${o.corrected}</b> · ${o.correction}`;
    } catch { }
  }
  $('occSave').onclick = async () => {
    const v = $('occActual').value; if (v === '') return;
    const r = await fetch('/api/occupancy/correct', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ actual: +v }) });
    const j = await r.json().catch(() => ({}));
    $('occMsg').textContent = r.ok ? `Saved: raw ${j.raw} → actual ${j.actual} (${j.model.mode} ${j.model.mode === 'factor' ? '×' + j.model.factor : (j.model.offset >= 0 ? '+' : '') + j.model.offset})` : (j.error || 'Failed');
    if (r.ok) { $('occActual').value = ''; setTimeout(poll, 3000); }
  };
  poll(); setInterval(poll, 5000);
})();
