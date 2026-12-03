/* Owner dashboard: filter the audit alerts. */
(() => {
  'use strict';
  const bar = document.getElementById('audit-filters'); if (!bar) return;
  const items = [...document.querySelectorAll('#audit-list li[data-g]')];
  bar.addEventListener('click', (e) => {
    const b = e.target.closest('[data-g]'); if (!b) return;
    bar.querySelectorAll('[data-g]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    let n = 0; items.forEach((li) => { const ok = b.dataset.g === 'all' || li.dataset.g === b.dataset.g; li.hidden = !ok; if (ok) n++; });
    document.getElementById('audit-none').hidden = n > 0 || !items.length;
  });
})();
