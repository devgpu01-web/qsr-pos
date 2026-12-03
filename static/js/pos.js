/* Counter screen: tap billing, modifiers, split payments, 86-mode, offline-safe charge. */
(() => {
  'use strict';
  const { $, $$, h, icon, vegDot, inr, paise, uuid, api, toast, Sheet, modSheet, askPin } = window.App;
  const root = $('#pos-root'); if (!root) return;
  const isOwner = root.dataset.owner === '1';
  let catalog = JSON.parse($('#catalog-data').textContent);
  const st = { cat: 'all', q: '', received: null, stockMode: false, cart: [], pay: 'CASH', discount: null, busy: false };

  /* ---------- totals (display only; the server recomputes everything) ---------- */
  function totals() {
    const sub = st.cart.reduce((a, l) => a + l.unit * l.qty, 0);
    const disc = Math.min(st.discount ? st.discount.amount : 0, sub);
    const tax = Math.round(((sub - disc) * parseFloat(catalog.shop.gst_rate)) / 100);
    const exact = sub - disc + tax; const total = Math.round(exact / 100) * 100;
    return { sub, disc, tax, total, round: total - exact, count: st.cart.reduce((a, l) => a + l.qty, 0) };
  }
  const splitCash = () => Math.max(0, paise($('#split-cash').value || 0) || 0);

  /* ---------- menu ---------- */
  function renderMenu() {
    const pills = $('#cat-pills');
    const pill = (id, label) => h('button', { type: 'button', class: 'chip shrink-0', role: 'tab', 'aria-pressed': String(String(st.cat) === String(id)), dataset: { cat: id } }, label);
    pills.replaceChildren(pill('all', 'All'), ...catalog.categories.map((c) => pill(c.id, c.name)));
    const q = st.q.trim().toLowerCase();
    const items = catalog.items.filter((i) => (q ? i.name.toLowerCase().includes(q) : st.cat === 'all' || String(i.cat) === String(st.cat)));
    $('#menu-grid').replaceChildren(...items.map(tile));
    if (!items.length) $('#menu-grid').replaceChildren(h('p', { class: 'col-span-full py-16 text-center text-ink-2' }, 'No items in this category.'));
  }
  function tile(i) {
    const inCart = st.cart.filter((l) => l.id === i.id).reduce((a, l) => a + l.qty, 0);
    const locked = !i.in_stock && !st.stockMode;
    return h('button', { type: 'button', class: `tile ${i.in_stock ? '' : 'is-out'} ${st.stockMode ? 'is-stock-mode' : ''}`, dataset: { id: i.id }, disabled: locked, 'aria-label': `${i.name}, ${inr(i.price)}${i.in_stock ? '' : ', out of stock'}` },
      h('span', { class: 'flex items-start justify-between gap-2' }, h('span', { class: 'text-[15px] font-medium leading-snug' }, i.name), vegDot(i.veg)),
      h('span', { class: 'flex items-end justify-between gap-2' },
        h('span', { class: 'text-[15px] font-semibold' }, inr(i.price)),
        st.stockMode ? h('span', { class: 'text-xs text-ink-2' }, i.in_stock ? 'Tap to mark out' : 'Tap to restock')
          : !i.in_stock ? h('span', { class: 'pill pill-bad' }, 'Out of stock')
            : inCart ? h('span', { class: 'qty-badge' }, inCart) : null));
  }
  $('#menu-search').addEventListener('input', (e) => { st.q = e.target.value; renderMenu(); });
  $('#cat-pills').addEventListener('click', (e) => { const b = e.target.closest('[data-cat]'); if (b) { st.cat = b.dataset.cat; renderMenu(); } });
  $('#menu-grid').addEventListener('click', (e) => {
    const t = e.target.closest('.tile'); if (!t) return;
    const item = catalog.items.find((i) => i.id === Number(t.dataset.id)); if (!item) return;
    if (st.stockMode) return toggleStock(item);
    if (!item.in_stock) return;
    if (item.mods.length) modSheet(item, { onAdd: (mods, qty) => addToCart(item, mods, qty) });
    else addToCart(item, [], 1);
  });
  $('#stock-mode').addEventListener('click', (e) => {
    st.stockMode = !st.stockMode; e.currentTarget.setAttribute('aria-pressed', String(st.stockMode));
    toast(st.stockMode ? 'Tap an item to mark it out of stock' : 'Back to billing'); renderMenu();
  });

  async function toggleStock(item) {
    const url = root.dataset.stockUrl.replace(/0\/$/, `${item.id}/`);
    item.in_stock = !item.in_stock; renderMenu();                       // optimistic
    toast(item.in_stock ? `${item.name} is back in stock` : `${item.name} marked out of stock`, item.in_stock ? 'ok' : '');
    const r = await window.OfflineSync.send({ type: 'stock', url, payload: { in_stock: item.in_stock }, key: `stock-${item.id}` });
    if (r.ok === false) { item.in_stock = !item.in_stock; renderMenu(); toast(r.data && r.data.error || 'Couldn’t update stock', 'bad'); }
  }

  /* ---------- cart ---------- */
  function addToCart(item, mods, qty) {
    const key = `${item.id}:${mods.map((m) => m.id).sort().join(',')}`;
    const line = st.cart.find((l) => l.key === key);
    if (line) line.qty = Math.min(50, line.qty + qty);
    else st.cart.push({ key, id: item.id, name: item.name, veg: item.veg, qty, mods, unit: paise(item.price) + mods.reduce((a, m) => a + paise(m.price), 0) });
    if (navigator.vibrate) navigator.vibrate(8);
    renderCart(); renderMenu();
  }
  function changeQty(key, d) {
    const l = st.cart.find((x) => x.key === key); if (!l) return;
    l.qty += d; if (l.qty <= 0) st.cart = st.cart.filter((x) => x !== l);
    if (l.qty > 50) l.qty = 50; renderCart(); renderMenu();
  }
  function renderCart() {
    const box = $('#cart-lines');
    box.replaceChildren(...(st.cart.length ? st.cart.map((l) => h('div', { class: 'flex items-start gap-3 border-b border-hair py-3 last:border-0' },
      vegDot(l.veg),
      h('div', { class: 'min-w-0 flex-1' }, h('p', { class: 'font-medium leading-snug' }, l.name),
        l.mods.length ? h('p', { class: 'text-sm text-ink-2' }, l.mods.map((m) => m.name).join(', ')) : null,
        h('p', { class: 'text-sm text-ink-2' }, inr(l.unit / 100) + ' each')),
      h('div', { class: 'flex items-center' },
        h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Remove one ${l.name}`, onclick: () => changeQty(l.key, -1) }, icon('minus')),
        h('span', { class: 'w-6 text-center font-semibold', 'aria-live': 'polite' }, l.qty),
        h('button', { type: 'button', class: 'icon-btn', 'aria-label': `Add one ${l.name}`, onclick: () => changeQty(l.key, 1) }, icon('plus'))),
      h('p', { class: 'w-16 text-right font-semibold' }, inr((l.unit * l.qty) / 100))))
      : [h('div', { class: 'flex h-full min-h-[120px] items-center justify-center px-6 text-center text-ink-2' }, 'Tap an item to start the order.')]));
    const t = totals();
    $('#t-sub').textContent = inr(t.sub / 100); $('#t-tax').textContent = inr(t.tax / 100); $('#t-total').textContent = inr(t.total / 100);
    $('#t-rate').textContent = `${parseFloat(catalog.shop.gst_rate)}%`;
    $('#t-disc-row').hidden = !t.disc; $('#t-disc').textContent = '-' + inr(t.disc / 100);
    $('#split-box').hidden = st.pay !== 'SPLIT';
    const cash = Math.min(splitCash(), t.total); $('#split-upi').textContent = inr((t.total - cash) / 100);
    const splitOk = st.pay !== 'SPLIT' || (splitCash() <= t.total);
    renderCash(t);
    const btn = $('#btn-charge'); btn.textContent = `Charge ${inr(t.total / 100)}`; btn.disabled = !st.cart.length || st.busy || !splitOk;
    $('#btn-discount').disabled = !st.cart.length;
    const bar = $('#cart-bar'); bar.hidden = !st.cart.length;
    $('#cart-bar-l').textContent = `View order · ${t.count} item${t.count === 1 ? '' : 's'}`; $('#cart-bar-r').textContent = inr(t.total / 100);
  }
  function renderCash(t) {
    const box = $('#cash-box'); box.hidden = st.pay !== 'CASH' || !st.cart.length; if (box.hidden) return;
    const r = (n) => n * 100; const total = t.total;
    const cands = [...new Set([Math.ceil(total / 5000) * 50, Math.ceil(total / 10000) * 100, 200, 500, 2000].map(r).filter((v) => v >= total && v > 0))].slice(0, 4);
    if (st.received !== null && st.received < total) st.received = null;
    $('#cash-chips').replaceChildren(h('button', { type: 'button', class: 'chip !min-h-[40px]', 'aria-pressed': String(st.received === null), onclick: () => { st.received = null; renderCart(); } }, 'Exact'),
      ...cands.map((v) => h('button', { type: 'button', class: 'chip !min-h-[40px]', 'aria-pressed': String(st.received === v), onclick: () => { st.received = v; renderCart(); } }, inr(v / 100))));
    const due = st.received !== null ? st.received - total : 0; $('#change-due').hidden = !(due > 0); $('#change-amt').textContent = inr(due / 100);
  }
  function resetOrder() {
    st.cart = []; st.received = null; st.q = ''; $('#menu-search').value = ''; st.discount = null; st.pay = 'CASH';
    $$('[data-pay]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.pay === 'CASH')));
    $('#split-cash').value = ''; $('#cust-phone').value = ''; $('#cust-optin').checked = false;
    Sheet.close('cart'); renderCart(); renderMenu();
  }
  $('#cart-clear').addEventListener('click', () => { st.cart = []; st.discount = null; renderCart(); renderMenu(); });
  $$('[data-pay]').forEach((b) => b.addEventListener('click', () => {
    st.pay = b.dataset.pay; $$('[data-pay]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    if (st.pay === 'SPLIT') $('#split-cash').focus(); renderCart();
  }));
  $('#split-cash').addEventListener('input', renderCart);
  $('#disc-remove').addEventListener('click', () => { st.discount = null; renderCart(); });
  $('#btn-discount').addEventListener('click', async () => {
    if (!navigator.onLine) return toast('Discounts need a connection so the owner PIN can be checked.', 'warn');
    const res = await askPin({ title: 'Apply discount', amount: true, needsPin: !isOwner });
    if (!res) return;
    const amount = paise(res.amount); const sub = totals().sub;
    if (amount > sub) return toast('Discount can’t be more than the bill.', 'bad');
    st.discount = { amount, reason: res.reason, pin: res.pin }; renderCart();
    toast(isOwner ? 'Discount applied' : 'Discount applied — PIN is checked when you charge', 'ok');
  });

  /* ---------- charge ---------- */
  function paymentsFor(t) {
    if (st.pay === 'CASH') return [{ method: 'CASH', amount: (t.total / 100).toFixed(2) }];
    if (st.pay === 'UPI') return [{ method: 'UPI', amount: (t.total / 100).toFixed(2) }];
    const cash = Math.min(splitCash(), t.total);
    return [{ method: 'CASH', amount: (cash / 100).toFixed(2) }, { method: 'UPI', amount: ((t.total - cash) / 100).toFixed(2) }].filter((p) => Number(p.amount) > 0);
  }
  function localReceipt(t, payments, phone) {
    const n = Number(localStorage.getItem('offlineSeq') || 0) + 1; localStorage.setItem('offlineSeq', n);
    const cgst = Math.round(t.tax / 2); const f = (p) => (p / 100).toFixed(2);
    return {
      token: null, ref: `L${n}`, when: new Date().toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }),
      shop: catalog.shop, items: st.cart.map((l) => ({ name: l.name, qty: l.qty, unit: f(l.unit), total: f(l.unit * l.qty), mods: l.mods.map((m) => ({ name: m.name, price: m.price })) })),
      subtotal: f(t.sub), discount: f(t.disc), gst_rate: String(parseFloat(catalog.shop.gst_rate)), cgst: f(cgst), sgst: f(t.tax - cgst),
      round_off: f(t.round), total: f(t.total), payments, paid: true, customer_phone: phone,
    };
  }
  async function charge() {
    if (!st.cart.length || st.busy) return;
    const t = totals(); const payments = paymentsFor(t); const phone = $('#cust-phone').value.trim();
    const payload = {
      items: st.cart.map((l) => ({ id: l.id, qty: l.qty, modifiers: l.mods.map((m) => m.id) })), payments,
      customer_phone: phone, opt_in: $('#cust-optin').checked,
    };
    const withDiscount = !!(st.discount && st.discount.amount > 0);
    if (withDiscount) Object.assign(payload, { discount: (t.disc / 100).toFixed(2), discount_reason: st.discount.reason, owner_pin: st.discount.pin });
    st.busy = true; renderCart();
    try {
      let r;
      if (withDiscount) {                       // never queued: the PIN must not sit in IndexedDB
        try { r = await api(root.dataset.orderUrl, { body: payload, key: uuid() }); }
        catch (_) { return toast('Connection lost. Remove the discount to bill offline.', 'bad'); }
      } else {
        r = await window.OfflineSync.send({ type: 'order', url: root.dataset.orderUrl, payload });
      }
      if (r.queued) { window.ReceiptUI.show(localReceipt(t, payments, phone), { queued: true }); resetOrder(); return; }
      if (r.ok) { window.ReceiptUI.show(r.data.receipt); resetOrder(); refreshCatalog(); return; }
      const err = (r.data && r.data.error) || 'Couldn’t place the order.';
      if (r.data && r.data.code === 'pin') st.discount = null;
      if (r.data && r.data.code === 'stock') refreshCatalog();
      toast(err, 'bad');
    } finally { st.busy = false; renderCart(); }
  }
  $('#btn-charge').addEventListener('click', charge);

  /* ---------- catalog freshness (other tablets, QR toggles) ---------- */
  async function refreshCatalog() {
    if (!navigator.onLine || (await window.OfflineSync.count()) > 0) return;
    try {
      const res = await fetch(root.dataset.catalogUrl, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
      if (res.ok) { catalog = await res.json(); renderMenu(); renderCart(); }
    } catch (_) { /* keep the page's embedded catalog */ }
  }
  setInterval(refreshCatalog, 30000);
  window.addEventListener('offline-synced', refreshCatalog);

  renderMenu(); renderCart();
})();
