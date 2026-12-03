/* IndexedDB mutation queue. Orders and stock toggles made offline are replayed with
   idempotency keys, so a flaky connection can never create duplicate bills. */
(() => {
  'use strict';
  const { api, uuid, toast } = window.App;
  const DB = 'pos-offline', STORE = 'queue';
  const pill = document.getElementById('sync-pill');
  let flushing = false, authBlocked = false;

  const open = () => new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE, { keyPath: 'key' });
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
  async function run(mode, fn) {
    const db = await open();
    return new Promise((res, rej) => {
      const tx = db.transaction(STORE, mode); const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => { db.close(); res(req && req.result); }; tx.onerror = () => { db.close(); rej(tx.error); };
    });
  }
  const all = () => run('readonly', (s) => s.getAll()).then((r) => (r || []).sort((a, b) => a.created - b.created));
  const put = (item) => run('readwrite', (s) => s.put(item));
  const del = (key) => run('readwrite', (s) => s.delete(key));

  async function render() {
    if (!pill) return;
    const items = await all().catch(() => []);
    const queued = items.filter((i) => !i.failed).length, failed = items.length - queued;
    let text, cls;
    if (!navigator.onLine) { text = `Offline • ${queued} Queued`; cls = 'pill-warn'; }
    else if (authBlocked && queued) { text = `Sign in to sync • ${queued}`; cls = 'pill-bad'; }
    else if (queued) { text = `Online • ${queued} Queued`; cls = 'pill-info'; }
    else { text = 'Online • Synced'; cls = 'pill-ok'; }
    if (failed) text += ` • ${failed} failed`;
    pill.textContent = text; pill.className = 'pill ' + cls;
  }

  async function enqueue({ key, type, url, payload }) {
    await put({ key, type, url, payload, created: Date.now(), failed: false });
    render();
  }

  async function flush() {
    if (flushing || !navigator.onLine) return;
    flushing = true;
    try {
      for (const item of (await all()).filter((i) => !i.failed)) {
        let r;
        try { r = await api(item.url, { body: item.payload, key: item.key }); } catch (_) { break; } // still offline
        if (r.status === 401 || r.status === 402 || r.status === 403) { authBlocked = true; break; }   // keep the queue; 402 = license needed
        authBlocked = false;
        if (r.ok) {
          await del(item.key);
          if (item.type === 'order' && r.data && r.data.token) toast(`Synced order #${r.data.token}`, 'ok');
          window.dispatchEvent(new CustomEvent('offline-synced', { detail: { type: item.type, data: r.data } }));
        } else if (r.status >= 500 || r.status === 429 || r.status === 408) {
          break; // server trouble: retry later
        } else {
          item.failed = true; item.error = (r.data && r.data.error) || 'Rejected';
          await put(item); toast(`Couldn't sync: ${item.error}`, 'bad');
        }
      }
    } finally { flushing = false; render(); }
  }

  /* Online: send now. Offline / network error / 5xx: queue and report {queued:true}. */
  async function send({ type, url, payload, key = uuid() }) {
    if (!navigator.onLine) { await enqueue({ key, type, url, payload }); return { queued: true, key }; }
    try {
      const r = await api(url, { body: payload, key });
      if (r.status >= 500) { await enqueue({ key, type, url, payload }); return { queued: true, key }; }
      if (r.ok && type === 'stock') del(key).catch(() => {});
      return r;
    } catch (_) {
      await enqueue({ key, type, url, payload }); return { queued: true, key };
    }
  }

  window.addEventListener('online', () => { render(); flush(); });
  window.addEventListener('offline', render);
  setInterval(flush, 15000);
  render(); flush();
  window.OfflineSync = { send, flush, count: async () => (await all().catch(() => [])).filter((i) => !i.failed).length };
})();
