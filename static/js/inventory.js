/* Raw-material stock: quick receive, waste, count; owner can add/edit materials. */
(() => {
  'use strict';
  const { $, $$, h, uuid, api, toast, Sheet } = window.App;
  const root = $('#inv-root'); if (!root) return;
  const isOwner = root.dataset.owner === '1';
  let mats = JSON.parse($('#materials-data').textContent);
  const st = { q: '', f: 'all' };
  const UNITS = { g: [['g', 1], ['kg', 1000]], ml: [['ml', 1], ['L', 1000]], pcs: [['pcs', 1]] };
  const PRESETS = { g: [['500 g', 500, 0], ['1 kg', 1, 1], ['5 kg', 5, 1]], ml: [['500 ml', 500, 0], ['1 L', 1, 1], ['5 L', 5, 1]], pcs: [['6', 6, 0], ['12', 12, 0], ['50', 50, 0]] };
  const LABEL = { ok: ['pill-ok', 'In stock'], low: ['pill-warn', 'Running low'], out: ['pill-bad', 'Out'] };
  const trim = (n, d) => String(parseFloat(Number(n).toFixed(d)));
  const fmtQty = (v, unit) => { v = Number(v); return (unit === 'g' || unit === 'ml') && Math.abs(v) >= 1000 ? `${trim(v / 1000, 2)} ${unit === 'g' ? 'kg' : 'L'}` : `${trim(v, 3)} ${unit}`; };
  const statusOf = (m) => (Number(m.stock) <= 0 ? 'out' : Number(m.low) > 0 && Number(m.stock) <= Number(m.low) ? 'low' : 'ok');
  const refresh = (m) => { m.status = statusOf(m); m.text = fmtQty(m.stock, m.unit); };

  function render() {
    $('#n-out').textContent = mats.filter((m) => m.status === 'out').length;
    $('#n-low').textContent = mats.filter((m) => m.status === 'low').length; $('#n-all').textContent = mats.length;
    const q = st.q.trim().toLowerCase();
    const list = mats.filter((m) => (st.f === 'all' || m.status === st.f) && (!q || m.name.toLowerCase().includes(q)))
      .sort((a, b) => ['out', 'low', 'ok'].indexOf(a.status) - ['out', 'low', 'ok'].indexOf(b.status) || a.name.localeCompare(b.name));
    $('#inv-count').textContent = `Showing ${list.length} of ${mats.length} materials`;
    $('#inv-list').replaceChildren(...(list.length ? list.map(row) : [h('p', { class: 'py-16 text-center text-ink-2' },
      mats.length ? 'Nothing matches.' : (isOwner ? 'No materials yet. Tap New to add your first one.' : 'The owner hasn’t added any materials yet.'))]));
  }
  function row(m) {
    const stock = Number(m.stock), low = Number(m.low);
    const meter = h('div', { class: 'meter mt-3', dataset: { s: m.status }, role: 'img', 'aria-label': `Stock level: ${LABEL[m.status][1]}` }, h('i'));
    meter.firstChild.style.width = Math.max(stock > 0 ? 4 : 0, Math.min(1, low > 0 ? stock / (low * 3) : stock > 0 ? 1 : 0) * 100) + '%';
    return h('div', { class: 'card p-4' },
      h('div', { class: 'flex items-start justify-between gap-3' },
        h('div', { class: 'min-w-0' }, h('p', { class: 'font-medium leading-snug' }, m.name), h('p', { class: 'text-sm text-ink-2' }, low > 0 ? `Alert below ${fmtQty(low, m.unit)}` : 'No alert level')),
        h('div', { class: 'text-right' }, h('p', { class: 'text-xl font-semibold' }, m.text), h('span', { class: 'pill mt-1 ' + LABEL[m.status][0] }, LABEL[m.status][1]))),
      meter,
      h('div', { class: 'mt-3 flex gap-2' },
        h('button', { type: 'button', class: 'btn btn-primary h-11 flex-1', onclick: () => openMove(m, 'purchase') }, 'Add stock'),
        h('button', { type: 'button', class: 'btn btn-secondary h-11', onclick: () => openMove(m, 'waste') }, 'Waste / count'),
        isOwner ? h('button', { type: 'button', class: 'btn-quiet', onclick: () => openMat(m) }, 'Edit') : null));
  }
  $('#inv-search').addEventListener('input', (e) => { st.q = e.target.value; render(); });
  $$('[data-stat]').forEach((b) => b.addEventListener('click', () => { st.f = b.dataset.stat; $$('[data-stat]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); render(); }));

  /* ---------- receive / waste / count ---------- */
  let cur = null, mode = 'purchase';
  const err = $('#mv-error'); const fail = (m) => { err.textContent = m; err.hidden = false; };
  function setMode(md) {
    mode = md; $$('[data-mode]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === md)));
    $('#mv-qty-label').textContent = { purchase: 'Quantity received', waste: 'Quantity wasted', adjust: 'Counted stock right now' }[md];
    $('#mv-note-label').textContent = md === 'purchase' ? 'Note (optional)' : 'Reason (required)';
    $('#mv-note').placeholder = md === 'purchase' ? 'e.g. Delivery from Sharma Traders' : md === 'waste' ? 'e.g. Dropped tray, expired' : 'e.g. Weekly stock count';
    $('#mv-submit').textContent = { purchase: 'Add stock', waste: 'Log waste', adjust: 'Set stock' }[md];
    $('#mv-pin-wrap').hidden = md === 'purchase' || isOwner; $('#mv-presets').hidden = md === 'adjust'; err.hidden = true;
  }
  function openMove(m, md) {
    cur = m; $('#mv-title').textContent = m.name; $('#mv-now').textContent = `In stock now: ${m.text}`;
    const units = UNITS[m.unit]; const sel = $('#mv-unit');
    sel.replaceChildren(...units.map(([l, mult]) => h('option', { value: mult }, l))); sel.value = units[0][1];
    $('#mv-presets').replaceChildren(...PRESETS[m.unit].map(([l, v, i]) => h('button', { type: 'button', class: 'chip', onclick: () => { $('#mv-qty').value = v; sel.value = units[i][1]; } }, '+ ' + l)));
    $('#mv-qty').value = ''; $('#mv-note').value = ''; $('#mv-pin').value = '';
    setMode(md); Sheet.open('move-sheet'); setTimeout(() => $('#mv-qty').focus(), 80);
  }
  $$('[data-mode]').forEach((b) => b.addEventListener('click', () => setMode(b.dataset.mode)));
  $('#move-form').addEventListener('submit', async (e) => {
    e.preventDefault(); err.hidden = true;
    const raw = parseFloat($('#mv-qty').value);
    if (!(raw >= 0) || (mode !== 'adjust' && !(raw > 0))) return fail('Enter a quantity.');
    const qty = String(Math.round(raw * Number($('#mv-unit').value) * 1000) / 1000);
    const note = $('#mv-note').value.trim(), pin = $('#mv-pin').value.trim();
    if (mode !== 'purchase' && note.length < 3) return fail('Add a short reason.');
    if (mode !== 'purchase' && !isOwner && !/^\d{4}$/.test(pin)) return fail('Enter the 4-digit owner PIN.');
    const url = root.dataset.moveUrl.replace(/0\/$/, `${cur.id}/`); const payload = { kind: mode, qty, note, pin };
    const btn = $('#mv-submit'); btn.disabled = true;
    try {
      if (mode === 'purchase') {
        const r = await window.OfflineSync.send({ type: 'stockin', url, payload, key: uuid() });
        if (r.queued) { cur.stock = String(Number(cur.stock) + Number(qty)); refresh(cur); toast('Saved offline — will sync', 'warn'); }
        else if (r.ok) { Object.assign(cur, r.data.material); toast(`Added to ${cur.name}`, 'ok'); }
        else return fail((r.data && r.data.error) || 'Couldn’t save.');
      } else {
        let r; try { r = await api(url, { body: payload, key: uuid() }); } catch (_) { return fail('This needs an internet connection.'); }
        if (!r.ok) return fail((r.data && r.data.error) || 'Couldn’t save.');
        Object.assign(cur, r.data.material); toast('Stock updated', 'ok');
      }
      Sheet.close('move-sheet'); render();
    } finally { btn.disabled = false; }
  });
  window.addEventListener('offline-synced', () => location.reload());

  /* ---------- owner: add / edit material ---------- */
  if (!isOwner) { render(); return; }
  let editing = null; const merr = $('#mat-error'); const mfail = (m) => { merr.textContent = m; merr.hidden = false; };
  function syncMult() {
    const u = $('#mat-unit').value; $('#mat-mult-wrap').hidden = u === 'pcs';
    $('#mat-mult').replaceChildren(...UNITS[u].map(([l, mult]) => h('option', { value: mult }, l)));
    $('#mat-mult').value = UNITS[u][0][1];
  }
  $('#mat-unit').addEventListener('change', syncMult);
  function openMat(m) {
    editing = m || null; merr.hidden = true;
    $('#mat-title').textContent = m ? 'Edit material' : 'New material';
    $('#mat-name').value = m ? m.name : ''; $('#mat-unit').value = m ? m.unit : 'pcs'; $('#mat-unit').disabled = !!m; syncMult();
    $('#mat-low').value = m ? m.low : ''; $('#mat-open').value = ''; $('#mat-open-wrap').hidden = !!m; $('#mat-archive').hidden = !m;
    Sheet.open('mat-sheet'); setTimeout(() => $('#mat-name').focus(), 80);
  }
  $('#new-material').addEventListener('click', () => openMat(null));
  async function saveMat(archive) {
    merr.hidden = true; const mult = Number($('#mat-mult').value) || 1; const num = (id) => String(Math.round((parseFloat($(id).value) || 0) * (editing ? 1 : mult) * 1000) / 1000);
    const low = editing ? String(Math.round((parseFloat($('#mat-low').value) || 0) * mult * 1000) / 1000) : num('#mat-low');
    if ($('#mat-name').value.trim().length < 2) return mfail('Give the material a name.');
    let r; try { r = await api(root.dataset.materialUrl, { body: { id: editing && editing.id, name: $('#mat-name').value, unit: $('#mat-unit').value, low, opening: num('#mat-open'), archive } }); }
    catch (_) { return mfail('This needs an internet connection.'); }
    if (!r.ok) return mfail((r.data && r.data.error) || 'Couldn’t save.');
    const m = r.data.material; mats = mats.filter((x) => x.id !== m.id); if (!r.data.archived) mats.push(m);
    Sheet.close('mat-sheet'); render(); toast(archive ? 'Material archived' : 'Saved', 'ok');
  }
  $('#mat-form').addEventListener('submit', (e) => { e.preventDefault(); saveMat(false); });
  $('#mat-archive').addEventListener('click', () => { if (confirm('Archive this material? It stays in history.')) saveMat(true); });
  render();
})();
