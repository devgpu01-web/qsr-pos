/* Menu stock board: search + category + stock filters (client-side, all data is on the page) and 1-tap switches. */
(() => {
  'use strict';
  const { $, $$, toast } = window.App;
  const root = $('#menu-root'); if (!root) return;
  const st = { q: '', cat: '', s: 'all' };
  const rows = $$('[data-row]', root), sections = $$('[data-section]', root);

  function apply() {
    const q = st.q.trim().toLowerCase(); let shown = 0;
    rows.forEach((r) => {
      const sec = r.closest('[data-section]');
      const ok = (!q || r.dataset.name.includes(q)) && (!st.cat || sec.dataset.cat === st.cat)
        && (st.s === 'all' || (st.s === 'in') === (r.dataset.stock === '1'));
      r.hidden = !ok; if (ok) shown++;
    });
    sections.forEach((sec) => { sec.hidden = !sec.querySelector('[data-row]:not([hidden])'); });
    $('#menu-none').hidden = shown > 0; $('#menu-count').textContent = `Showing ${shown} of ${rows.length} items`;
  }
  $('#menu-q').addEventListener('input', (e) => { st.q = e.target.value; apply(); });
  $('#menu-cat').addEventListener('change', (e) => { st.cat = e.target.value; apply(); });
  $$('[data-s]', root).forEach((b) => b.addEventListener('click', () => { st.s = b.dataset.s; $$('[data-s]', root).forEach((x) => x.setAttribute('aria-pressed', String(x === b))); apply(); }));

  const paint = (b, on) => {
    b.setAttribute('aria-checked', String(on)); b.textContent = on ? 'In stock' : 'Out'; b.closest('[data-row]').dataset.stock = on ? '1' : '0';
    b.classList.toggle('bg-ok-tint', on); b.classList.toggle('text-ok', on); b.classList.toggle('bg-bad-tint', !on); b.classList.toggle('text-bad', !on);
  };
  $$('[data-stock-toggle]', root).forEach((b) => b.addEventListener('click', async () => {
    const on = b.getAttribute('aria-checked') !== 'true'; paint(b, on); apply();
    const r = await window.OfflineSync.send({ type: 'stock', url: root.dataset.stockUrl.replace(/0\/$/, `${b.dataset.id}/`), payload: { in_stock: on }, key: `stock-${b.dataset.id}` });
    if (r.ok === false) { paint(b, !on); apply(); toast('Couldn’t update stock', 'bad'); } else toast(on ? `${b.dataset.name} is back` : `${b.dataset.name} marked out`, on ? 'ok' : '');
  }));
  apply();
})();
