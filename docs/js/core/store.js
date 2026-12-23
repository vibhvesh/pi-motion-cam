/* Pi Motion Cam web — event log with full pictures, kept on this device (IndexedDB, newest 300 events). */
'use strict';
const SStore = (() => {
  const MAX = 300; let db = null;
  const open = () => db ||= new Promise((res, rej) => {
    const q = indexedDB.open('pmc15', 1);
    q.onupgradeneeded = () => { q.result.createObjectStore('events', { keyPath: 'id' }); q.result.createObjectStore('photos'); };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const tx = async (mode, fn) => { const d = await open(); return new Promise((res, rej) => { const t = d.transaction(['events', 'photos'], mode), r = fn(t.objectStore('events'), t.objectStore('photos')); t.oncomplete = () => res(r?.result); t.onerror = t.onabort = () => rej(t.error); }); };
  async function all() { try { return (await tx('readonly', e => e.getAll())).sort((a, b) => a.t - b.t); } catch (e) { console.warn('event store', e); return []; } }
  async function put(ev, photo) {
    try {
      await tx('readwrite', (e, p) => { e.put(ev); if (photo) p.put(photo, ev.id); });
      const S = SC.S; while (S.events.length > MAX) { const old = S.events.shift(); await tx('readwrite', (e, p) => { e.delete(old.id); p.delete(old.id); }); }
    } catch (e) { console.warn('event not saved', e); }
  }
  const photo = id => tx('readonly', (e, p) => p.get(id)).catch(() => null);
  const clear = () => tx('readwrite', (e, p) => { e.clear(); p.clear(); });
  return { all, put, photo, clear };
})();
