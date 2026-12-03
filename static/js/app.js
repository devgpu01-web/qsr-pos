/* Shared helpers: DOM builder, money, API, toasts, sheets, owner-PIN prompt, service worker. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const SVGNS = 'http://www.w3.org/2000/svg';

  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  function icon(name) {
    const svg = document.createElementNS(SVGNS, 'svg');
    svg.setAttribute('class', 'ic'); svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS(SVGNS, 'use'); use.setAttribute('href', '#i-' + name);
    svg.append(use); return svg;
  }
  const vegDot = (veg) => h('span', { class: 'veg ' + (veg ? 'veg-yes' : 'veg-no'), role: 'img', 'aria-label': veg ? 'Veg' : 'Non-veg' });

  function inr(v) {
    const n = Number(v); const [w, f] = Math.abs(n).toFixed(2).split('.');
    const whole = w.length > 3 ? w.slice(0, -3).replace(/\B(?=(\d\d)+(?!\d))/g, ',') + ',' + w.slice(-3) : w;
    return (n < 0 ? '-' : '') + '₹' + whole + (f === '00' ? '' : '.' + f);
  }
  const paise = (v) => Math.round(parseFloat(v) * 100);
  const csrf = () => ($('meta[name=csrf-token]') || {}).content || '';
  function uuid() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const b = crypto.getRandomValues(new Uint8Array(16)); b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    const x = [...b].map((n) => n.toString(16).padStart(2, '0')).join('');
    return `${x.slice(0, 8)}-${x.slice(8, 12)}-${x.slice(12, 16)}-${x.slice(16, 20)}-${x.slice(20)}`;
  }
  /* Rejects (TypeError) on network failure; otherwise resolves {ok,status,data}. */
  async function api(url, { method = 'POST', body, key } = {}) {
    const headers = { 'X-CSRFToken': csrf(), Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (key) headers['Idempotency-Key'] = key;
    const res = await fetch(url, { method, headers, credentials: 'same-origin', body: body !== undefined ? JSON.stringify(body) : undefined });
    let data = null; try { data = await res.json(); } catch (_) { /* non-JSON */ }
    return { ok: res.ok && !(data && data.ok === false), status: res.status, data };
  }
  function toast(msg, kind = '') {
    const t = h('div', { class: 'toast' + (kind ? ' toast-' + kind : '') }, msg);
    $('#toasts').append(t); setTimeout(() => t.remove(), 2600);
  }

  /* Sheets: bottom sheet on phones, slide-over on desktop */
  const scrim = $('#scrim'); const stack = [];
  const Sheet = {
    open(id) {
      const el = document.getElementById(id); if (!el) return;
      el.classList.add('is-open'); if (el.getAttribute('role') === 'dialog') el.setAttribute('aria-hidden', 'false');
      scrim.classList.add('is-open'); if (!stack.includes(id)) stack.push(id);
    },
    close(id) {
      const el = document.getElementById(id); if (!el) return;
      el.classList.remove('is-open'); if (el.getAttribute('role') === 'dialog') el.setAttribute('aria-hidden', 'true');
      const i = stack.indexOf(id); if (i > -1) stack.splice(i, 1);
      if (!stack.length) scrim.classList.remove('is-open');
      el.dispatchEvent(new Event('sheet:close'));
    },
    closeTop() { if (stack.length) this.close(stack[stack.length - 1]); },
  };
  scrim.addEventListener('click', () => Sheet.closeTop());
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') Sheet.closeTop(); });
  document.addEventListener('click', (e) => {
    const o = e.target.closest('[data-open-sheet]'); if (o) return Sheet.open(o.dataset.openSheet);
    const c = e.target.closest('[data-close-sheet]'); if (c) Sheet.close(c.dataset.closeSheet);
  });

  /* Add-on / quantity sheet shared by the counter and the QR menu */
  function modSheet(item, { addLabel = 'Add', onAdd }) {
    const sheet = $('#mod-sheet'); const sel = new Set(); let qty = 1;
    const unit = () => paise(item.price) + item.mods.filter((m) => sel.has(m.id)).reduce((a, m) => a + paise(m.price), 0);
    const addBtn = h('button', { type: 'button', class: 'btn btn-primary h-14 flex-1 text-base' });
    const qtyEl = h('span', { class: 'w-8 text-center text-lg font-semibold', 'aria-live': 'polite' }, '1');
    const update = () => { qtyEl.textContent = qty; addBtn.textContent = `${addLabel} · ${inr((unit() * qty) / 100)}`; };
    const chips = item.mods.map((m) => h('button', {
      type: 'button', class: 'chip', 'aria-pressed': 'false',
      onclick: (ev) => {
        const b = ev.currentTarget;
        if (sel.has(m.id)) { sel.delete(m.id); b.setAttribute('aria-pressed', 'false'); } else { sel.add(m.id); b.setAttribute('aria-pressed', 'true'); }
        update();
      },
    }, m.name + (paise(m.price) > 0 ? ` +${inr(m.price)}` : '')));
    addBtn.onclick = () => { onAdd(item.mods.filter((m) => sel.has(m.id)), qty); Sheet.close('mod-sheet'); };
    sheet.replaceChildren(
      h('div', { class: 'flex items-start justify-between gap-3 px-5 pt-5' },
        h('div', { class: 'flex items-start gap-2' }, vegDot(item.veg), h('div', {}, h('h2', { id: 'mod-title', class: 'text-lg' }, item.name), h('p', { class: 'text-sm text-ink-2' }, inr(item.price)))),
        h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'Close', dataset: { closeSheet: 'mod-sheet' } }, icon('x'))),
      h('div', { class: 'px-5 py-4' }, chips.length ? [h('p', { class: 'label' }, 'Add-ons'), h('div', { class: 'flex flex-wrap gap-2' }, chips)] : null),
      h('div', { class: 'flex items-center gap-3 px-5 pb-5' },
        h('div', { class: 'flex items-center rounded-xl bg-black/5' },
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'Fewer', onclick: () => { qty = Math.max(1, qty - 1); update(); } }, icon('minus')),
          qtyEl,
          h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'More', onclick: () => { qty = Math.min(50, qty + 1); update(); } }, icon('plus'))),
        addBtn));
    update(); Sheet.open('mod-sheet');
  }

  /* Owner-PIN prompt. Resolves {amount, reason, pin} or null. The PIN is verified on the SERVER. */
  function askPin({ title = 'Owner approval', sub = 'This is recorded in the audit log.', amount = false, needsPin = true, error = '' } = {}) {
    return new Promise((resolve) => {
      const sheet = $('#pin-sheet'), form = $('#pin-form'), err = $('#pin-error');
      $('#pin-title').textContent = title; $('#pin-sub').textContent = sub;
      $('#pin-amount-wrap').hidden = !amount; $('#pin-code-wrap').hidden = !needsPin;
      $('#pin-amount').value = ''; $('#pin-code').value = '';
      if (!error) $('#pin-reason').value = '';
      err.hidden = !error; err.textContent = error;
      let done = false;
      const finish = (v) => {
        if (done) return; done = true;
        form.removeEventListener('submit', onSubmit); sheet.removeEventListener('sheet:close', onClose);
        if (v) Sheet.close('pin-sheet'); resolve(v);
      };
      const fail = (m) => { err.textContent = m; err.hidden = false; };
      const onClose = () => finish(null);
      const onSubmit = (e) => {
        e.preventDefault();
        const reason = $('#pin-reason').value.trim(), pin = $('#pin-code').value.trim(), amt = $('#pin-amount').value.trim();
        if (amount && !(parseFloat(amt) > 0)) return fail('Enter the discount amount.');
        if (reason.length < 3) return fail('Add a short reason.');
        if (needsPin && !/^\d{4}$/.test(pin)) return fail('Enter the 4-digit owner PIN.');
        finish({ amount: amt, reason, pin });
      };
      form.addEventListener('submit', onSubmit); sheet.addEventListener('sheet:close', onClose);
      Sheet.open('pin-sheet');
      setTimeout(() => (amount ? $('#pin-amount') : $('#pin-reason')).focus(), 80);
    });
  }

  /* Service worker + cache hygiene */
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
  const lo = $('#logout-form');
  if (lo) lo.addEventListener('submit', () => {
    if (navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage({ type: 'purge' });
  });
  document.addEventListener('click', (e) => {
    const c = e.target.closest('[data-copy]'); if (!c) return;
    navigator.clipboard.writeText(c.dataset.copy).then(() => toast('Copied', 'ok'), () => toast('Select and copy it manually', 'warn'));
  });
  const fs = $('[data-fullscreen]');
  if (fs) fs.addEventListener('dblclick', () => { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.(); });

  window.App = { $, $$, h, icon, vegDot, inr, paise, csrf, uuid, api, toast, Sheet, modSheet, askPin };
})();
