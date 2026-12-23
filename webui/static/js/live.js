/* Dashboard: live picture, locked items, people. */
'use strict';
(() => {
  const STATE = { ok: '✅ in place', moved: '⚠️ moved', missing: '❌ missing', covered: '🙈 hidden by a person' }; let lockedAt = '';
  async function refresh() {
    try {
      const s = await api('/api/status'), on = s.camera_age != null && s.camera_age < 10, c = on ? s.camera.counts || {} : {};
      $('svc').textContent = on ? 'Camera running' : 'Camera: ' + s.service_state; $('svc').className = 'pill ' + (on ? 'ok' : 'bad');
      $('liveInfo').textContent = on ? `On: ${(s.camera.modules || []).map(m => FEATURES[m] || m).join(', ') || 'no feature'} · ${s.camera.detector || 'detector'} · ${s.camera.detect_ms} ms per picture` : 'No live picture. Is the camera program running? Settings > System > Start.';
      $('theftCard').hidden = !c.theft; $('workCard').hidden = !c.work;
      if (c.theft) {
        const t = c.theft; $('theftState').textContent = { off: 'Not locked.', learning: 'Finding every item…', locked: `${t.locked} items locked. ${t.items.filter(i => i.state === 'moved' || i.state === 'missing').length} moved or missing.` }[t.phase];
        const key = JSON.stringify(t.items); if (key !== lockedAt) { lockedAt = key; $('theftItems').innerHTML = t.items.map(i => `<figure class="${esc(i.state)}"><img src="/api/theft/item/${esc(i.id)}.jpg?${Date.now()}" alt=""><figcaption><b>${esc(i.label)}</b><br>${STATE[i.state]}</figcaption></figure>`).join(''); }
      }
      if (c.work) $('workPeople').innerHTML = (c.work.people || []).map(p => `<p><b>Person ${p.no}: ${esc(p.state)}</b>${p.work ? ` · ${esc(p.work)}, about ${p.rate} per minute` : ''}<br><span class="hint">Still ${p.still_s} s · worked ${p.worked_s} s · idle ${p.idle_s} s in total</span></p>`).join('') || '<p class="hint">Nobody in the zone.</p>';
    } catch (e) { $('svc').textContent = 'Dashboard offline'; $('svc').className = 'pill bad'; }
  }
  const send = a => attempt(() => api('/api/theft/' + a, { method: 'POST' }), a === 'lock' ? 'Locking what the camera sees now' : 'Unlocked');
  $('thLock').onclick = () => send('lock'); $('thUnlock').onclick = () => send('unlock');
  $('live').src = '/stream.mjpg'; refresh(); setInterval(refresh, 2000);
})();
