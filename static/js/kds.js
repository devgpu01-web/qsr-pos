/* KDS: live prep timers (amber 8 min, red 15 min) + optimistic stage bumps. */
(() => {
  'use strict';
  const { $$, toast } = window.App;
  const board = document.getElementById('kds-board'); if (!board) return;
  const pad = (n) => String(n).padStart(2, '0');
  const ORDER = ['PENDING', 'PREPARING', 'READY'];
  const LABEL = { PENDING: 'Start preparing', PREPARING: 'Mark ready', READY: 'Handed over' };

  function tick() {
    const now = Date.now();
    $$('[data-card]', board).forEach((card) => {
      const s = Math.max(0, Math.floor((now - Date.parse(card.dataset.created)) / 1000));
      const t = card.querySelector('[data-timer]'); if (t) t.textContent = `${pad(Math.floor(s / 60))}:${pad(s % 60)}`;
      card.dataset.age = s >= 900 ? 'red' : s >= 480 ? 'amber' : 'ok';
    });
    $$('.kcol', board).forEach((col) => {
      const n = col.querySelectorAll('[data-card]:not([hidden])').length; const c = col.querySelector('[data-count]'); if (c) c.textContent = n;
      const t = document.querySelector(`[data-tabcount="${col.dataset.col}"]`); if (t) t.textContent = n;
    });
  }
  document.querySelectorAll('#kds-tabs [data-tab]').forEach((b) => b.addEventListener('click', () => {
    board.dataset.tab = b.dataset.tab;
    document.querySelectorAll('#kds-tabs [data-tab]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
  }));
  tick(); setInterval(tick, 1000);
  document.body.addEventListener('htmx:afterSwap', tick);

  document.body.addEventListener('htmx:beforeRequest', (e) => {
    const btn = e.detail.elt; if (!btn.matches || !btn.matches('[data-advance]')) return;
    const card = btn.closest('[data-card]'); const next = ORDER[ORDER.indexOf(btn.dataset.from) + 1];
    if (!next) card.hidden = true;                                   // handed over
    else {
      const list = board.querySelector(`[data-col="${next}"] [data-list]`);
      list.querySelectorAll('[data-empty]').forEach((n) => n.remove()); list.append(card);
      if (next === 'READY') card.dataset.created = new Date().toISOString();
      btn.dataset.from = next; btn.textContent = LABEL[next];
    }
    tick();
  });
  const recover = () => { toast('Couldn’t reach the server — refreshing', 'warn'); window.htmx && window.htmx.ajax('GET', board.getAttribute('hx-get'), { target: '#kds-board', swap: 'innerHTML' }); };
  document.body.addEventListener('htmx:sendError', recover);
  document.body.addEventListener('htmx:responseError', recover);
})();
