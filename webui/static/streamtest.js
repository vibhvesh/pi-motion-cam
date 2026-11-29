// 📡 Live stream test (dashboard) — own module. Uses api()/esc()/toast() from app.js and the /api/test/<id> routes.
(() => {
  const $ = id => document.getElementById(id);
  let sid = null, timer = null, samples = [];
  async function loadSamples() {
    try {
      const j = await api('/api/streams/samples'); samples = j.samples || [];
      $('sSample').innerHTML = '<option value="">— sample streams —</option>' + samples.map((s, i) => `<option value="${i}">${esc(s.scene)} · ${esc(s.kind)} · ${esc(s.name)}</option>`).join('');
      if (!j.ytdlp) $('sInfo').textContent = '⚠️ yt-dlp is not installed on the Pi, so YouTube links will fail (RTSP/HLS/MJPEG still work).';
    } catch (e) { $('sInfo').textContent = 'Could not load samples: ' + e.message; }
  }
  $('sSample').onchange = () => {
    const s = samples[$('sSample').value]; if (!s) return;
    $('sUrl').value = s.url;
    $('sInfo').textContent = s.shows + (s.kind === 'rtsp' ? ' — start the relay first on the Pi: ./tools/rtsp_relay.sh' : '');
  };
  async function poll() {
    const s = await api('/api/test/' + sid).catch(() => null); if (!s) return;
    const p = s.progress;
    $('sProg').textContent = `${s.name} · ` + (p ? `${p.connected ? '🟢 connected' : '🟡 connecting'} · ${p.elapsed}s / ${p.duration}s · analysed ${p.frame} frames (${p.fps} fps)${p.reconnects ? ' · reconnects ' + p.reconnects : ''}` : 'connecting…') + (s.running ? ' · running' : ' · finished');
    if (s.counts) $('sRes').innerHTML = '<p>' + Object.entries(s.counts).map(([m, o]) => `<span class="pill">${esc(m)}: ${esc(JSON.stringify(o))}</span>`).join(' ') + '</p>';
    $('sLog').textContent = s.log;
    if (s.running) return;
    clearInterval(timer); $('sStop').hidden = true; $('sRun').disabled = false; $('sLive').src = `/api/test/${sid}/last.jpg?t=${Date.now()}`;
    if (!s.result) { $('sRes').innerHTML = '<p class="hint">❌ Stream test failed — see the process log (dead URL, no network, or yt-dlp missing).</p>'; return; }
    const r = s.result;
    $('sRes').innerHTML = `<h3>Result: ${r.events.length} event(s) in ${(r.progress || p || {}).elapsed ?? "?"} s</h3><p>` +
      Object.entries(r.summary || {}).map(([m, o]) => `<span class="pill">${esc(m)}: ${esc(JSON.stringify(o))}</span>`).join(' ') + '</p>' +
      (r.modules.length ? '' : '<p class="hint">No modules are enabled — enable some in 🧩 Modules first.</p>') +
      r.events.slice().reverse().map(e => `<div class="ev ${esc(e.severity)}">${e.snapshot ? `<a href="/api/test/${sid}/captures/${encodeURIComponent(e.snapshot)}" target="_blank"><img src="/api/test/${sid}/captures/${encodeURIComponent(e.snapshot)}" alt=""></a>` : ''}
        <div><b>${esc(e.module)}</b> · ${esc(e.type)} · <span class="hint">${esc(e.timestamp)} · source=${esc(e.source)}</span><br>${esc(e.message)}</div></div>`).join('');
  }
  $('streamForm').onsubmit = async e => {
    e.preventDefault(); $('sRes').innerHTML = ''; $('sProg').textContent = 'Starting…';
    try {
      const j = await api('/api/streamtest', { method: 'POST', json: { url: $('sUrl').value.trim(), duration: $('sDur').value, telegram: $('sTg').checked } });
      sid = j.id; $('sLive').hidden = false; $('sLive').src = `/api/test/${sid}/stream.mjpg`; $('sStop').hidden = false; $('sRun').disabled = true;
      clearInterval(timer); timer = setInterval(poll, 1000);
    } catch (err) { $('sProg').textContent = '❌ ' + err.message; }
  };
  $('sStop').onclick = () => sid && api(`/api/test/${sid}/stop`, { method: 'POST' });
  loadSamples();
})();
