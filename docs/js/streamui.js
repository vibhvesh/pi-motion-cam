/* Pi Motion Cam web — UI for the 📡 Stream URL source (own module; logic in js/stream.js, relay client in js/relay.js). */
(() => {
  const { $, esc, S, G, modules } = SC;
  let list = [];
  const CAT = { traffic: '🚗 Traffic', farm: '🐄 Farm & field', field: '🐄 Farm & field', shop: '🛍️ Shops & stores', public: '🏙️ Public places', people: '🏙️ Public places', india: '🇮🇳 India', other: '📡 Other' };
  const how = s => s.browser ? 'direct' : s.kind === 'youtube' ? 'via relay (YouTube)' : 'via relay';
  async function fill() {
    list = await SStream.samples();
    const groups = {};
    list.forEach((s, i) => { const g = CAT[s.category || s.scene] || CAT.other; (groups[g] ||= []).push([s, i]); });
    $('streamSample').innerHTML = '<option value="">— sample live streams —</option>' + Object.entries(groups).map(([g, xs]) =>
      `<optgroup label="${esc(g)}">` + xs.map(([s, i]) => `<option value="${i}">${esc(s.name)} · ${how(s)}</option>`).join('') + '</optgroup>').join('');
  }
  const info = (html, err) => { $('streamInfo').innerHTML = html; $('streamInfo').className = err ? 'err' : 'hint'; };
  $('streamBtn').onclick = () => { $('streamPanel').hidden = false; $('filePanel').hidden = true; if (!list.length) fill(); };
  $('streamClose').onclick = () => { if (SStream.active()) SStream.stop(); $('streamPanel').hidden = true; };
  $('streamSample').onchange = () => {
    const s = list[$('streamSample').value]; if (!s) return;
    $('streamUrl').value = s.url;
    info(`${esc(s.shows || '')} <span class="hint">(${s.browser ? 'plays directly in the browser' : 'plays through the relay server'})</span>`);
  };
  $('relayUrl').value = G.relayUrl || ''; $('relayUrl').placeholder = SRelay.DEFAULT;
  $('relayUrl').onchange = () => { G.relayUrl = $('relayUrl').value.trim(); SC.saveG(); SC.toast('Relay: ' + SRelay.base()); };
  $('streamGo').onclick = async () => {
    $('streamResults').innerHTML = '';
    const url = $('streamUrl').value.trim();
    if (SStream.needsRelay(SStream.kindOf(url))) info('Opening through the relay server… the first use after a quiet period can take up to a minute while the free server wakes up.');
    try { $('streamGo').disabled = true; await SStream.start(url); }
    catch (e) { if (SStream.active()) SStream.stop(); info(esc(e.message), true); SC.toast(e.message, 'warning'); }
    finally { $('streamGo').disabled = false; }
  };
  $('streamStop').onclick = () => SStream.stop();
  $('stopBtn').addEventListener('click', () => { if (SStream.active()) SStream.stop(); }, true);
  $('startBtn').addEventListener('click', () => { if (SStream.active()) SStream.stop(); }, true);   // camera takes over
  $('testFile').addEventListener('change', () => { if (SStream.active()) SStream.stop(); $('streamPanel').hidden = true; }, true);
  UI.onStreamState = (st, res) => {
    $('streamStop').hidden = st !== 'running'; $('streamGo').hidden = st === 'running';
    if (st === 'embed') {
      info(`▶️ The YouTube video is playing below as a <b>preview</b>, but it can't be analysed right now: YouTube refuses the free cloud relay (it blocks datacenter IPs). ` +
        `To analyse YouTube: run <code>tools/relay_tunnel.sh</code> on your Pi/PC (home internet works) and put its https://…trycloudflare.com address in <b>Relay server</b> below — or use the Pi dashboard's stream test. ` +
        `Traffic HLS samples (marked "direct") analyse right away.<br><span class="hint">${esc(res.why || '').slice(0, 160)}</span>`);
      $('streamStop').hidden = false; $('streamGo').hidden = true; return;
    }
    if (st === 'running') { info(`🟢 Analysing ${res.title ? '<b>' + esc(res.title) + '</b> ' : ''}<code>${esc(res.url)}</code>${res.relay ? ' via the relay' : ''} with the enabled modules. Press ■ Stop for a summary.`); return; }
    if (!res) return;
    info(`Stopped after ${res.secs}s.`);
    const by = {}; for (const e of res.events) by[e.module + ' · ' + e.type] = (by[e.module + ' · ' + e.type] || 0) + 1;
    $('streamResults').innerHTML = `<h4>Stream result: ${res.events.length} event(s) in ${res.secs}s</h4><div class="res">` +
      (Object.entries(by).map(([k, v]) => `<span>${esc(k)}: <b>${v}</b></span>`).join('') || '<span>No events — enable modules in the Modules tab, or wait for activity.</span>') + '</div>' +
      (modules.some(m => m.cfg.enabled) ? '' : '<p class="err">No modules are enabled.</p>');
  };
})();
