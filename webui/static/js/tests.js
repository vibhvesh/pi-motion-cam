/* Dashboard: run one feature on an uploaded file or on a live stream. Both use the /api/test/<id> routes. */
'use strict';
(() => {
  function runner(p) {   // p: 't' (file) or 's' (stream), the prefix of the element ids
    let id = null, timer = null; const el = n => $(p + n);
    async function poll() {
      const s = await api('/api/test/' + id).catch(() => null); if (!s) return; const g = s.progress; el('Log').textContent = s.log;
      el('Prog').textContent = !g ? 'Connecting…' : g.kind === 'stream' ? `${g.connected ? 'Connected' : 'Connecting'} · ${g.elapsed} of ${g.duration} s` : `${s.name} · ${g.video_time} s${g.total ? ` · ${Math.round(100 * g.frame / g.total)} %` : ''}`; if (s.running) return;
      clearInterval(timer); el('Stop').hidden = true; el('Run').disabled = false; el('Live').src = `/api/test/${id}/last.jpg?${Date.now()}`; el('Prog').textContent = 'Finished';
      el('Res').innerHTML = s.result ? `<h3>${s.result.events.length} event${s.result.events.length === 1 ? '' : 's'}</h3>` + s.result.events.slice().reverse().map(e => eventRow(e, `/api/test/${id}/captures/`)).join('') : '<p>❌ It did not work. Open the program log below for the reason.</p>';
    }
    el('Stop').onclick = () => id && api(`/api/test/${id}/stop`, { method: 'POST' });
    return async start => { el('Res').innerHTML = ''; el('Prog').textContent = 'Starting…'; try { id = (await start()).id; el('Live').hidden = false; el('Live').src = `/api/test/${id}/stream.mjpg`; el('Stop').hidden = false; el('Run').disabled = true; clearInterval(timer); timer = setInterval(poll, 1000); } catch (e) { el('Prog').textContent = '❌ ' + e.message; } };
  }
  const file = runner('t'), stream = runner('s'); let samples = [];
  $('testForm').onsubmit = e => { e.preventDefault(); const f = new FormData(e.target); f.set('feature', $('tFeature').value); file(() => api('/api/test', { method: 'POST', body: f })); };
  $('streamForm').onsubmit = e => { e.preventDefault(); stream(() => api('/api/streamtest', { json: { url: $('sUrl').value.trim(), duration: $('sDur').value, telegram: $('sTg').checked, feature: $('tFeature').value } })); };
  $('sSample').onchange = () => { const s = samples[$('sSample').value]; if (s) { $('sUrl').value = s.url; $('sInfo').textContent = s.shows || ''; } };
  loaders.test = async () => { if (samples.length) return; const j = await api('/api/streams/samples'); samples = j.samples || []; $('sSample').innerHTML = '<option value="">Sample live streams</option>' + samples.map((s, i) => `<option value="${i}">${esc(s.scene)} · ${esc(s.name)}</option>`).join(''); if (!j.ytdlp) $('sInfo').textContent = 'YouTube links need yt-dlp on this computer. The other links work.'; };
})();
