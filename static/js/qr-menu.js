/* Public QR menu: browse, add-ons, WhatsApp number, UPI or pay-at-counter. */
(() => {
  'use strict';
  const { $, $$, h, icon, vegDot, inr, paise, uuid, api, toast, Sheet, modSheet } = window.App;
  const root = $('#qr-root'); if (!root) return;
  let catalog = JSON.parse($('#catalog-data').textContent);
  const st = { cat: 'all', q: '', cart: [], pay: 'UPI', busy: false };
  const open = catalog.shop.accepting_qr;

  function totals() {
    const sub = st.cart.reduce((a, l) => a + l.unit * l.qty, 0);
    const tax = Math.round((sub * parseFloat(catalog.shop.gst_rate)) / 100);
    return { sub, tax, total: Math.round((sub + tax) / 100) * 100, count: st.cart.reduce((a, l) => a + l.qty, 0) };
  }
  function render() {
    const pill = (id, l) => h('button', { type: 'button', class: 'chip shrink-0', role: 'tab', 'aria-pressed': String(String(st.cat) === String(id)), dataset: { cat: id } }, l);
    $('#qr-cats').replaceChildren(pill('all', 'All'), ...catalog.categories.map((c) => pill(c.id, c.name)));
    const q = st.q.trim().toLowerCase();
    const items = catalog.items.filter((i) => (q ? i.name.toLowerCase().includes(q) : st.cat === 'all' || String(i.cat) === String(st.cat)));
    $('#qr-list').replaceChildren(...items.map((i) => {
      const n = st.cart.filter((l) => l.id === i.id).reduce((a, l) => a + l.qty, 0);
      return h('div', { class: 'card flex items-center gap-3 p-3' + (i.in_stock ? '' : ' opacity-60') },
        vegDot(i.veg),
        h('div', { class: 'min-w-0 flex-1' }, h('p', { class: 'font-medium leading-snug' }, i.name), h('p', { class: 'text-sm text-ink-2' }, inr(i.price))),
        !i.in_stock ? h('span', { class: 'pill pill-bad' }, 'Out of stock')
          : [n ? h('span', { class: 'qty-badge' }, n) : null,
            h('button', { type: 'button', class: 'btn btn-secondary h-11 w-11 !px-0', disabled: !open, 'aria-label': `Add ${i.name}`, dataset: { add: i.id } }, icon('plus'))]);
    }));
    const t = totals(); const bar = $('#qr-bar'); bar.hidden = !st.cart.length;
    $('#qr-bar-l').textContent = `View order · ${t.count} item${t.count === 1 ? '' : 's'}`; $('#qr-bar-r').textContent = inr(t.total / 100);
    $('#qr-lines').replaceChildren(...st.cart.map((l) => h('div', { class: 'flex items-center gap-3 border-b border-hair py-2.5 last:border-0' },
      h('div', { class: 'min-w-0 flex-1' }, h('p', { class: 'font-medium' }, l.name), l.mods.length ? h('p', { class: 'text-sm text-ink-2' }, l.mods.map((m) => m.name).join(', ')) : null),
      h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'Fewer', onclick: () => bump(l, -1) }, icon('minus')),
      h('span', { class: 'w-5 text-center font-semibold' }, l.qty),
      h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'More', onclick: () => bump(l, 1) }, icon('plus')),
      h('span', { class: 'w-14 text-right font-semibold' }, inr((l.unit * l.qty) / 100)))));
    $('#q-sub').textContent = inr(t.sub / 100); $('#q-tax').textContent = inr(t.tax / 100); $('#q-total').textContent = inr(t.total / 100);
    $('#q-rate').textContent = parseFloat(catalog.shop.gst_rate) + '%';
    $('#q-submit').disabled = st.busy || !st.cart.length || !open;
    if (!st.cart.length) Sheet.close('qr-sheet');
  }
  function bump(l, d) { l.qty = Math.min(50, l.qty + d); if (l.qty <= 0) st.cart = st.cart.filter((x) => x !== l); render(); }
  function add(item, mods, qty) {
    const key = `${item.id}:${mods.map((m) => m.id).sort().join(',')}`; const line = st.cart.find((l) => l.key === key);
    if (line) line.qty = Math.min(50, line.qty + qty);
    else st.cart.push({ key, id: item.id, name: item.name, qty, mods, unit: paise(item.price) + mods.reduce((a, m) => a + paise(m.price), 0) });
    render();
  }
  $('#qr-search').addEventListener('input', (e) => { st.q = e.target.value; render(); });
  $('#qr-cats').addEventListener('click', (e) => { const b = e.target.closest('[data-cat]'); if (b) { st.cat = b.dataset.cat; render(); } });
  $('#qr-list').addEventListener('click', (e) => {
    const b = e.target.closest('[data-add]'); if (!b) return;
    const item = catalog.items.find((i) => i.id === Number(b.dataset.add));
    if (item.mods.length) modSheet(item, { onAdd: (m, q) => add(item, m, q) }); else add(item, [], 1);
  });
  $$('[data-qpay]').forEach((b) => b.addEventListener('click', () => { st.pay = b.dataset.qpay; $$('[data-qpay]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); }));

  const key = uuid();                       // one key per checkout attempt: double taps can't create two orders
  $('#q-submit').addEventListener('click', async () => {
    const err = $('#q-error'); err.hidden = true;
    const phone = $('#q-phone').value.replace(/\D/g, '').slice(-10);
    if (!/^[6-9]\d{9}$/.test(phone)) { err.textContent = 'Enter a valid 10-digit WhatsApp number.'; err.hidden = false; return; }
    st.busy = true; render();
    try {
      const r = await api(root.dataset.placeUrl, { key, body: { items: st.cart.map((l) => ({ id: l.id, qty: l.qty, modifiers: l.mods.map((m) => m.id) })), phone, opt_in: $('#q-optin').checked, pay: st.pay } });
      if (r.ok) { location.href = r.data.track_url; return; }
      err.textContent = (r.data && r.data.error) || 'Couldn’t place the order. Please try again.'; err.hidden = false;
    } catch (_) { err.textContent = 'No connection. Check your internet and try again.'; err.hidden = false; }
    st.busy = false; render();
  });

  setInterval(async () => {                 // live out-of-stock updates
    try {
      const res = await fetch(root.dataset.stockUrl, { headers: { Accept: 'application/json' } }); if (!res.ok) return;
      const map = await res.json(); catalog.items.forEach((i) => { if (String(i.id) in map) i.in_stock = map[i.id]; }); render();
    } catch (_) { /* ignore */ }
  }, 20000);
  render();
})();
