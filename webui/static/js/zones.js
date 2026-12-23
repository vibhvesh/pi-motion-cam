/* Dashboard: draw farm / work zones and boxes around items for the theft watch. */
'use strict';
(() => {
  const cv = $('drawCv'), cx = cv.getContext('2d'); let pts = [], mods = {};
  const name = () => $('drawMod').value, box = () => name() === 'theft', key = () => box() ? 'boxes' : 'zones', list = () => mods[name()]?.[key()] || [];
  const corners = ([x, y, w, h]) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
  const rect = () => { const [a, b] = pts, r = v => +v.toFixed(3); return [r(Math.min(a[0], b[0])), r(Math.min(a[1], b[1])), r(Math.abs(a[0] - b[0])), r(Math.abs(a[1] - b[1]))]; };
  function paint() {
    const W = cv.width = $('snap').naturalWidth || 640, H = cv.height = $('snap').naturalHeight || 360, u = W / 640; cx.lineWidth = 3 * u; cx.font = `${16 * u}px system-ui`;
    const poly = (p, col, label) => { if (!p.length) return; cx.strokeStyle = cx.fillStyle = col; cx.beginPath(); p.forEach(([x, y]) => cx.lineTo(x * W, y * H)); cx.closePath(); cx.stroke(); p.forEach(([x, y]) => cx.fillRect(x * W - 4 * u, y * H - 4 * u, 8 * u, 8 * u)); if (label) cx.fillText(label, p[0][0] * W + 6 * u, p[0][1] * H + 20 * u); };
    list().forEach(z => poly(box() ? corners(z.box) : z.points, '#7aa2f7', z.name)); poly(box() && pts.length === 2 ? corners(rect()) : pts, '#9ece6a');
    $('drawHelp').textContent = box() ? 'Tap two opposite corners of the item, give it a name, then Save. The items are locked again after saving.' : 'Tap the corners of the zone (3 or more), then Save. Without a zone the whole picture is watched.';
    $('geomList').innerHTML = list().map((z, i) => `<div class="row"><b>${esc(z.name)}</b><button data-i="${i}">Delete</button></div>`).join('');
    $('geomList').querySelectorAll('button').forEach(b => b.onclick = () => store(list().filter((_, i) => i !== +b.dataset.i), 'Deleted'));
  }
  const load = async () => { mods = (await api('/api/config')).modules || {}; paint(); };
  const store = (v, msg) => attempt(async () => { await saveCfg(`modules.${name()}.${key()}`, v, { replace: true }); pts = []; $('zoneName').value = ''; await load(); }, msg);
  const snap = () => { $('snap').src = '/snapshot.jpg?t=' + Date.now(); };
  $('snap').onload = paint; loaders.draw = () => { snap(); load(); }; $('drawSnap').onclick = snap; $('drawMod').onchange = () => { pts = []; paint(); };
  cv.addEventListener('pointerdown', e => { const r = cv.getBoundingClientRect(); pts.push([+((e.clientX - r.left) / r.width).toFixed(3), +((e.clientY - r.top) / r.height).toFixed(3)]); if (box()) pts = pts.slice(-2); paint(); });
  $('drawUndo').onclick = () => { pts.pop(); paint(); }; $('drawClear').onclick = () => { pts = []; paint(); };
  $('drawSave').onclick = () => {
    const n = $('zoneName').value.trim(), i = list().length + 1;
    if (box()) { if (pts.length < 2 || !rect()[2] || !rect()[3]) return toast('Tap two corners first', 1); return store([...list(), { name: n || 'Item ' + i, box: rect() }], 'Item added'); }
    if (pts.length < 3) return toast('A zone needs 3 or more points', 1); store([...list(), { name: n || 'Zone ' + i, points: pts }], 'Zone saved');
  };
})();
