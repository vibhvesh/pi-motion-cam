/* Pi Motion Cam web — UI for the 📡 Stream URL source (own module; logic lives in js/stream.js). */
(() => {
  const { $, esc, S, modules } = SC;
  let list = [];
  const PI_URL = 'http://<pi-ip>:8080 → 🧪 Test → 📡 Live stream test';
  async function fill() {
    list = await SStream.samples();
    $('streamSample').innerHTML = '<option value="">— sample live streams —</option>' + list.map((s, i) =>
      `<option value="${i}">${s.browser ? '✅' : '🍓 Pi only'} · ${esc(s.scene)} · ${esc(s.name)}</option>`).join('');
  }
  const info = (html, err) => { $('streamInfo').innerHTML = html; $('streamInfo').className = err ? 'err' : 'hint'; };
  $('streamBtn').onclick = () => { $('streamPanel').hidden = false; $('filePanel').hidden = true; if (!list.length) fill(); $('streamUrl').focus(); };
  $('streamClose').onclick = () => { if (SStream.active()) SStream.stop(); $('streamPanel').hidden = true; };
  $('streamSample').onchange = () => {
    const s = list[$('streamSample').value]; if (!s) return;
    $('streamUrl').value = s.url;
    info(`${esc(s.shows)}` + (s.browser ? '' : `<br>⚠️ ${esc(SStream.PI_ONLY[s.kind] || 'Pi only')} (${esc(PI_URL)})`), !s.browser);
  };
  $('streamGo').onclick = async () => {
    $('streamResults').innerHTML = '';
    try {
      $('streamGo').disabled = true;
      await SStream.start($('streamUrl').value);
    } catch (e) {
      if (SStream.active()) SStream.stop();
      info(esc(e.message) + (e.piOnly ? '' : ' — check the URL works and allows CORS.'), true); SC.toast(e.message, 'warning');
    } finally { $('streamGo').disabled = false; }
  };
  $('streamStop').onclick = () => SStream.stop();
  $('stopBtn').addEventListener('click', () => { if (SStream.active()) SStream.stop(); }, true);
  $('startBtn').addEventListener('click', () => { if (SStream.active()) SStream.stop(); }, true);   // camera takes over
  $('testFile').addEventListener('change', () => { if (SStream.active()) SStream.stop(); $('streamPanel').hidden = true; }, true);
  UI.onStreamState = (st, res) => {
    $('streamStop').hidden = st !== 'running'; $('streamGo').hidden = st === 'running';
    if (st === 'running') { info(`🟢 Analysing <code>${esc(res.url)}</code> with the enabled modules. Press ■ Stop for a summary.`); return; }
    if (!res) return;
    info(`Stopped after ${res.secs}s.`);
    const by = {}; for (const e of res.events) by[e.module + ' · ' + e.type] = (by[e.module + ' · ' + e.type] || 0) + 1;
    $('streamResults').innerHTML = `<h4>Stream result: ${res.events.length} event(s) in ${res.secs}s</h4><div class="res">` +
      (Object.entries(by).map(([k, v]) => `<span>${esc(k)}: <b>${v}</b></span>`).join('') || '<span>No events — enable modules in the Modules tab, or wait for activity.</span>') + '</div>' +
      (modules.some(m => m.cfg.enabled) ? '' : '<p class="err">No modules are enabled.</p>');
  };
})();
