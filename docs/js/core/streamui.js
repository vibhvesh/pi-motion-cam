/* Pi Motion Cam web — UI for the 📡 Stream URL source (logic in js/core/stream.js, relay client in js/core/relay.js). */
(() => {
  const { $, esc, G } = SC;
  let list = [];
  const CAT = { traffic: '🚗 Traffic', farm: '🐄 Farm & field', field: '🐄 Farm & field', shop: '🛍️ Shops & stores', public: '🏙️ Public places', people: '🏙️ Public places', india: '🇮🇳 India', other: '📡 Other' };
  const how = s => s.browser ? 'direct' : s.kind === 'youtube' ? 'via relay (YouTube)' : 'via relay';
  async function fill() {
    list = await SStream.samples();
    const groups = {};
    list.forEach((s, i) => { const g = CAT[s.category || s.scene] || CAT.other; (groups[g] ||= []).push([s, i]); });
    $('streamSample').innerHTML = '<option value="">Sample live streams</option>' + Object.entries(groups).map(([g, xs]) =>
      `<optgroup label="${esc(g)}">` + xs.map(([s, i]) => `<option value="${i}">${esc(s.name)} · ${how(s)}</option>`).join('') + '</optgroup>').join('');
  }
  const info = (html, err) => { $('streamInfo').innerHTML = html; $('streamInfo').className = err ? 'err' : 'hint'; };
  $('streamBtn').onclick = () => { $('streamPanel').hidden = !$('streamPanel').hidden; if (!list.length) fill(); };
  $('streamClose').onclick = () => { if (SStream.active()) SStream.stop(); $('streamPanel').hidden = true; };
  $('streamSample').onchange = () => {
    const s = list[$('streamSample').value]; if (!s) return;
    $('streamUrl').value = s.url;
    info(`${esc(s.shows || '')} <span class="hint">(${s.browser ? 'plays directly in the browser' : 'plays through the relay server'})</span>`);
  };
  $('relayUrl').value = G.relayUrl || ''; $('relayUrl').placeholder = SRelay.DEFAULT;
  $('relayUrl').onchange = () => { G.relayUrl = $('relayUrl').value.trim(); SC.saveG(); SC.toast('Relay: ' + SRelay.base()); };
  $('streamGo').onclick = async () => {
    const url = $('streamUrl').value.trim();
    if (SStream.needsRelay(SStream.kindOf(url))) info('Opening through the relay server… the first use after a quiet period can take up to a minute while the free server wakes up.');
    try { $('streamGo').disabled = true; await SStream.start(url); }
    catch (e) { if (SStream.active()) SStream.stop(); info(esc(e.message), true); SC.toast(e.message, 'warning'); }
    finally { $('streamGo').disabled = false; }
  };
  $('streamStop').onclick = () => SStream.stop();
  for (const [id, ev] of [['startBtn', 'click'], ['testFile', 'change']]) $(id).addEventListener(ev, () => { if (SStream.active()) SStream.stop(); }, true);   // camera or file takes over
  UI.onStreamState = (st, res) => {
    $('streamStop').hidden = st !== 'running'; $('streamGo').hidden = st === 'running';
    if (st === 'embed') {
      info(`The YouTube video plays below, but only as a <b>preview</b>: YouTube blocks the free cloud relay, so it cannot be analysed here. ` +
        `To analyse YouTube, run <code>tools/relay_tunnel.sh</code> on your Pi or PC and put its https address under <b>Relay server</b>. Samples marked "direct" work right away.<br><span class="hint">${esc(res.why || '').slice(0, 160)}</span>`);
      $('streamStop').hidden = false; $('streamGo').hidden = true; return;
    }
    if (st === 'running') { info(`🟢 Watching ${res.title ? '<b>' + esc(res.title) + '</b> ' : ''}<code>${esc(res.url)}</code>${res.relay ? ' via the relay' : ''}.`); return; }
    if (!res) return;
    info(`Stopped after ${res.secs} s: ${res.events.length} event${res.events.length === 1 ? '' : 's'}, saved in the list below.`);
  };
})();
