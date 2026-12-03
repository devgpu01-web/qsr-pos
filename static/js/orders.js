/* Orders: receipts, take payment, and PIN-gated cancel / void. */
(() => {
  'use strict';
  const { $, $$, h, api, toast, askPin } = window.App;
  const root = $('#orders-root'); if (!root) return;
  const isOwner = root.dataset.owner === '1';
  const url = (tpl, id) => tpl.replace(/0\/(?!.*0\/)/, `${id}/`);
  const refresh = () => window.htmx.trigger('#orders-list', 'refresh');

  document.addEventListener('click', (e) => {            // filter chips (re-rendered by the server with live counts)
    const b = e.target.closest('#order-filters [data-f]'); if (!b) return;
    $('#order-f').value = b.dataset.f; $('#order-page').value = 1; refresh();
  });

  async function post(id, body) {
    try { return await api(url(root.dataset.actionUrl, id), { body }); }
    catch (_) { toast('This needs an internet connection.', 'warn'); return null; }
  }
  root.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]'); if (!btn) return;
    const card = btn.closest('[data-order]'); const id = card.dataset.id, token = card.dataset.token;
    const act = btn.dataset.act;
    if (act === 'receipt') {
      try { const r = await api(url(root.dataset.receiptUrl, id), { method: 'GET' }); if (r.ok) window.ReceiptUI.show(r.data.receipt); }
      catch (_) { toast('Receipt needs a connection.', 'warn'); }
    } else if (act === 'pay') {
      const total = card.dataset.total;
      btn.replaceWith(h('span', { class: 'flex gap-2' },
        h('button', { type: 'button', class: 'btn btn-primary h-11', dataset: { act: 'pay-cash' } }, 'Cash'),
        h('button', { type: 'button', class: 'btn btn-primary h-11', dataset: { act: 'pay-upi' } }, 'UPI')));
      card.dataset.total = total;
    } else if (act === 'pay-cash' || act === 'pay-upi') {
      const total = card.dataset.total; const r = await post(id, { action: 'pay', cash: act === 'pay-cash' ? total : 0, upi: act === 'pay-upi' ? total : 0 });
      if (r && r.ok) { toast(`#${token} paid`, 'ok'); refresh(); } else if (r) toast((r.data && r.data.error) || 'Couldn’t record payment', 'bad');
    } else if (act === 'cancel') {
      const paid = card.querySelector('.pill-ok') && /Paid/.test(card.textContent);
      let error = '';
      for (;;) {
        const res = await askPin({ title: `${paid ? 'Void bill' : 'Cancel KOT'} #${token}`, sub: 'Recorded in the audit log. The kitchen is told straight away.', needsPin: !isOwner, error });
        if (!res) return;
        const r = await post(id, { action: 'cancel', reason: res.reason, pin: res.pin }); if (!r) return;
        if (r.ok) { toast(`#${token} cancelled`, 'ok'); return refresh(); }
        if (r.data && r.data.code === 'pin') { error = r.data.error; continue; }
        return toast((r.data && r.data.error) || 'Couldn’t cancel', 'bad');
      }
    }
  });
})();
