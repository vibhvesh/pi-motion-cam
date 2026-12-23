/* Pi Motion Cam web — page: feature selector, source buttons, event list, settings. Feature panels live in js/features/. */
'use strict';
(async () => {
  const { $, esc, G, S, features } = SC, on = (id, fn, ev = 'click') => $(id).addEventListener(ev, fn);
  const download = (name, text, type) => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); };

  // ---------- features ----------
  $('features').innerHTML = features.map((f, i) => `<button data-f="${f.id}"><b>${f.icon} ${i + 1}. ${esc(f.name)}</b><span>${esc(f.sub)}</span></button>`).join('');
  $('features').onclick = e => { const b = e.target.closest('[data-f]'); if (b && b.dataset.f !== G.feature) SC.setFeature(b.dataset.f); };
  UI.onFeature = () => {
    const f = SC.active(); document.querySelectorAll('#features button').forEach(b => { const me = b.dataset.f === f.id; b.classList.toggle('on', me); b.setAttribute('aria-pressed', me); });
    $('panelTitle').textContent = f.icon + ' ' + f.name; f.panel($('panel')); UI.refresh(); list();
  };
  UI.refresh = () => SC.active().refresh?.($('panel'));
  setInterval(() => { if (S.running) UI.refresh(); }, 700);

  // ---------- sources ----------
  UI.onRunning = run => { $('sources').hidden = run; $('running').hidden = !run; $('flipBtn').hidden = S.source !== 'camera'; $('pauseBtn').hidden = !S.source.startsWith('file:') || !!S.still; $('pauseBtn').textContent = '⏸ Pause'; $('empty').hidden = run || !!S.held; if (run) $('stage').scrollIntoView({ block: 'nearest' }); UI.refresh(); };
  on('startBtn', () => { $('streamPanel').hidden = true; SC.start(); }); on('stopBtn', () => SStream.active() ? SStream.stop() : SC.stop()); on('flipBtn', SC.switchCamera);
  on('pauseBtn', () => { const v = S.video; if (v.paused) v.play(); else v.pause(); $('pauseBtn').textContent = v.paused ? '▶ Play' : '⏸ Pause'; });
  on('testFile', async e => { const file = e.target.files[0]; e.target.value = ''; if (!file) return; $('streamPanel').hidden = true; try { await SC.startFile(file); } catch (err) { SC.status(err.message); SC.toast(err.message, 'warning'); } }, 'change');
  UI.onModel = () => { const m = SEngine.state.model; $('model').textContent = S.detErr ? '⚠ detector off' : m ? (m === 'tiny' ? 'Accurate model' : 'Fast model') : ''; $('model').classList.toggle('warn', !!S.detErr); };

  // ---------- events ----------
  const row = e => { const f = features.find(x => x.id === e.f); return `<button class="ev ${e.sev}" data-id="${e.id}"><span class="pic"><img src="${e.thumb}" alt="">${e.crop ? `<img class="crop" src="${e.crop}" alt="">` : ''}</span><span><b>${esc(f?.types[e.type] || e.type)}</b>${esc(e.msg)}<small>${new Date(e.t).toLocaleString()}${e.src === 'camera' ? '' : ' · ' + esc(e.src.replace(/^(file|stream):/, ''))}</small></span></button>`; };
  const mine = () => S.events.filter(e => e.f === G.feature);
  function list() { const m = mine(); $('evCount').textContent = m.length; $('evList').innerHTML = m.slice(-60).reverse().map(row).join('') || '<p class="hint">No events yet. Each event is saved here with a marked photo.</p>'; }
  UI.onEvent = () => { list(); UI.refresh(); };
  $('evList').onclick = async e => {
    const id = e.target.closest('[data-id]')?.dataset.id, ev = S.events.find(x => x.id === id); if (!ev) return; const p = await SStore.photo(id) || ev.thumb;
    $('photoImg').src = $('photoSave').href = p; $('photoSave').download = `${ev.type}_${new Date(ev.t).toISOString().slice(0, 19).replace(/:/g, '-')}.jpg`; $('photoMsg').textContent = ev.msg; $('photoDlg').showModal();
  };
  on('photoClose', () => $('photoDlg').close());
  on('evCsv', () => { const q = s => `"${String(s ?? '').replace(/"/g, '""')}"`; download(`${G.feature}_events.csv`, 'time,event,severity,message,source,details\n' + mine().map(e => [new Date(e.t).toISOString(), e.type, e.sev, e.msg, e.src, e.data ? JSON.stringify(e.data) : ''].map(q).join(',')).join('\n'), 'text/csv'); });
  on('evClear', async () => { if (confirm('Delete all saved events and photos, for all four features?')) { S.events = []; await SStore.clear(); list(); } });

  // ---------- settings ----------
  const reload = async () => { if (S.running) { await SC.loadModels(); SC.status(S.detErr ? '⚠ ' + S.detErr : 'Running'); } };
  $('gModel').value = G.model; on('gModel', e => { G.model = e.target.value; SC.saveG(); reload(); }, 'change');
  $('gConf').value = $('gConfV').textContent = G.conf; on('gConf', e => { G.conf = +e.target.value; $('gConfV').textContent = G.conf; SC.saveG(); }, 'input');
  $('gNight').value = G.night; on('gNight', e => { G.night = e.target.value; SC.saveG(); }, 'change');
  for (const [id, k] of [['gSound', 'sound'], ['tgOn', 'tgOn']]) { $(id).checked = G[k]; on(id, e => { G[k] = e.target.checked; SC.saveG(); }, 'change'); }
  for (const [id, k] of [['tgToken', 'tgToken'], ['tgChat', 'tgChat']]) { $(id).value = G[k]; on(id, e => { G[k] = e.target.value.trim(); SC.saveG(); }, 'change'); }
  on('tgTest', async () => { if (await SEvents.telegram('Pi Motion Cam: test message ✅')) SC.toast('Test message sent'); });
  on('cfgPi', () => download('features.yaml', piYaml(), 'text/yaml'));
  function piYaml() {   // web settings -> the modules: section of the Pi config.yaml
    const c = id => features.find(f => f.id === id).cfg, zs = z => z.length ? '\n' + z.map(q => `      - {name: ${JSON.stringify(q.name)}, points: ${JSON.stringify(q.points)}}`).join('\n') : ' []', [f, t, w, p] = ['farm', 'theft', 'work', 'plates'].map(c), is = id => G.feature === id;
    return `# From the Pi Motion Cam web app v${SC.VERSION}. Paste over the "modules:" section of config.yaml.
modules:
  farm:
    enabled: ${is('farm')}
    alert_cattle: ${f.alertCattle}
    alert_animal: ${f.alertAnimal}
    alert_human: ${f.alertHuman}
    zones:${zs(f.zones)}
  theft:
    enabled: ${is('theft')}
    auto_lock: ${t.auto}
    interval_seconds: ${t.every}
    sensitivity: ${t.sens}
    small_items: ${t.small}
    boxes: []
  work:
    enabled: ${is('work')}
    idle_seconds: ${w.idleSec}
    sleep_seconds: ${w.sleepSec}
    sensitivity: ${w.sensitivity}
    alert_idle: ${w.alertIdle}
    alert_sleep: ${w.alertSleep}
    zones:${zs(w.zones)}
  plates:
    enabled: ${is('plates')}
    min_vehicle_percent: ${p.minVeh}
    indian_only: ${p.indianOnly}
    watchlist: ${JSON.stringify(p.watch.toUpperCase().split(/[\s,;]+/).filter(Boolean))}
`;
  }

  // ---------- start ----------
  $('ver').textContent = 'v' + SC.VERSION; SPipe.init(); if (!features.some(f => f.id === G.feature)) G.feature = 'farm';
  const old = SC.LS.get('mod_farm', null), farm = features[0]; if (old?.zones?.length && !SC.LS.get('f15_farm', null)) { farm.cfg.zones = old.zones; farm.save(); }   // keep the boundary drawn in v13 / v14
  UI.onFeature(); S.events = [...await SStore.all(), ...S.events]; list(); UI.ready = true;
})();
