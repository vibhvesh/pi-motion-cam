/* Dashboard: Telegram, camera, password, system. */
'use strict';
(() => {
  const gb = b => (b / 1e9).toFixed(1) + ' GB';
  loaders.settings = async () => {
    const c = await api('/api/config'), t = c.events?.telegram || {}; $('tgOn').checked = !!t.enabled; $('tgTok').value = t.bot_token || ''; $('tgChat').value = t.chat_id || ''; $('webPw').value = c.web?.password || '';
    $('camSrc').value = c.camera?.source ?? 'picamera'; $('detModel').value = c.detector?.model || 'auto'; $('detConf').value = c.detector?.confidence ?? 0.4;
    const s = await api('/api/status'); $('sys').innerHTML = [['Processor', s.cpu_temp != null ? s.cpu_temp.toFixed(1) + ' °C' : 'unknown'], ['Free disk', `${gb(s.disk_free)} of ${gb(s.disk_total)}`], ['Load', s.load.map(x => x.toFixed(1)).join(' ')], ['Free memory', s.mem_avail_kb ? gb(s.mem_avail_kb * 1024) : 'unknown'], ['Camera service', s.service_state], ['Address', s.url]].map(([k, v]) => `<div><span class="hint">${k}</span><b>${esc(v)}</b></div>`).join('');
  };
  $('tgForm').onsubmit = e => { e.preventDefault(); attempt(() => saveCfg('events.telegram', { enabled: $('tgOn').checked, bot_token: $('tgTok').value.trim(), chat_id: $('tgChat').value.trim() }), 'Saved'); };
  $('tgTest').onclick = () => attempt(() => api('/api/telegram/test', { method: 'POST' }), 'Test message sent');
  $('camForm').onsubmit = e => { e.preventDefault(); attempt(async () => { await saveCfg('camera', { source: $('camSrc').value.trim() || 'picamera' }); await saveCfg('detector', { model: $('detModel').value, confidence: +$('detConf').value }, { restart: true }); }, 'Saved'); };
  $('webPwSave').onclick = () => attempt(() => saveCfg('web', { password: $('webPw').value }), 'Password saved');
  document.querySelectorAll('[data-svc]').forEach(b => b.onclick = () => attempt(() => api('/api/service/' + b.dataset.svc, { method: 'POST' }), 'Done'));
  $('logBtn').onclick = () => attempt(async () => { $('logs').textContent = (await api('/api/logs?n=300')).text || 'The log is empty.'; $('logs').hidden = false; $('logs').scrollTop = 1e9; });
})();
