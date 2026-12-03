/* Receipts: Web Bluetooth ESC/POS (58/80 mm), @media print fallback, WhatsApp receipt. */
(() => {
  'use strict';
  const { $, h, inr, toast, Sheet } = window.App;
  const SERVICES = ['000018f0-0000-1000-8000-00805f9b34fb', 'e7810a71-73ae-499d-8c15-faa9aef0c3f2',
    '0000ff00-0000-1000-8000-00805f9b34fb', '49535343-fe7d-4ae5-8fa9-9fafd205e455', '0000ffe0-0000-1000-8000-00805f9b34fb'];
  let device = null, characteristic = null;

  const cols = () => (localStorage.getItem('printerCols') === '48' ? 48 : 32);
  const money = (v) => 'Rs.' + Number(v).toFixed(2);   // most ₹2,000 printers have no ₹ glyph
  const ascii = (s) => String(s).replace(/₹/g, 'Rs.').replace(/[^\x20-\x7E]/g, '?');

  function wrap(text, width) {
    const out = []; let line = '';
    for (const word of String(text).split(/\s+/)) {
      if (!word) continue;
      if ((line + ' ' + word).trim().length > width) {
        if (line) out.push(line);
        line = word; while (line.length > width) { out.push(line.slice(0, width)); line = line.slice(width); }
      } else line = (line + ' ' + word).trim();
    }
    if (line) out.push(line); return out;
  }
  const pad = (l, r, c) => l + ' '.repeat(Math.max(1, c - l.length - r.length)) + r;

  /* One layout, two renderers (ESC/POS bytes and printable HTML). */
  function layout(r, c) {
    const L = []; const add = (s = '', o = {}) => L.push({ s, ...o });
    const center = (t, o = {}) => wrap(t, c).forEach((x) => add(x, { a: 1, ...o }));
    center(r.shop.name, { b: true, big: true });
    if (r.shop.address) center(r.shop.address);
    if (r.shop.phone) center('Ph: ' + r.shop.phone);
    if (r.shop.gstin) center('GSTIN: ' + r.shop.gstin);
    if (r.shop.fssai) center('FSSAI: ' + r.shop.fssai);
    add('-'.repeat(c));
    add(r.token ? 'TOKEN #' + r.token : 'OFFLINE ' + (r.ref || ''), { a: 1, b: true, big: true });
    add(r.when, { a: 1 });
    add('-'.repeat(c));
    for (const it of r.items) {
      const right = money(it.total); const parts = wrap(`${it.qty} x ${it.name}`, c - right.length - 1);
      add(pad(parts[0] || '', right, c)); parts.slice(1).forEach((p) => add('  ' + p));
      for (const m of it.mods || []) add(pad('  + ' + m.name, Number(m.price) > 0 ? money(m.price) : '', c).slice(0, c));
    }
    add('-'.repeat(c));
    add(pad('Subtotal', money(r.subtotal), c));
    if (Number(r.discount) > 0) add(pad('Discount', '-' + money(r.discount), c));
    const half = Number(r.gst_rate) / 2;
    add(pad(`CGST ${half}%`, money(r.cgst), c)); add(pad(`SGST ${half}%`, money(r.sgst), c));
    if (Number(r.round_off) !== 0) add(pad('Round off', money(r.round_off), c));
    add(pad('TOTAL', money(r.total), c), { b: true });
    add('-'.repeat(c));
    if (r.paid) (r.payments || []).forEach((p) => add(pad(p.method === 'CASH' ? 'Cash' : 'UPI', money(p.amount), c)));
    add(r.paid ? 'PAID' : 'PAYMENT PENDING', { a: 1, b: true });
    if (r.shop.footer) center(r.shop.footer);
    return L;
  }

  function encode(r, c) {
    const bytes = [];
    const raw = (...x) => bytes.push(...x);
    const text = (s) => { for (const ch of ascii(s)) bytes.push(ch.charCodeAt(0)); };
    raw(0x1b, 0x40);                                            // init
    for (const l of layout(r, c)) {
      raw(0x1b, 0x61, l.a || 0, 0x1b, 0x45, l.b ? 1 : 0, 0x1d, 0x21, l.big ? 0x11 : 0);
      text(l.s); raw(0x0a);
    }
    raw(0x1b, 0x61, 0, 0x1b, 0x45, 0, 0x1d, 0x21, 0, 0x1b, 0x64, 4, 0x1d, 0x56, 0x42, 0x00); // reset, feed, cut
    return new Uint8Array(bytes);
  }

  function setPrinterLabel() {
    const el = $('#rc-printer'); if (!el) return;
    el.textContent = device && device.gatt && device.gatt.connected ? `Printer: ${device.name || 'connected'}` : 'Printer: not connected';
  }
  async function getCharacteristic() {
    if (characteristic && device.gatt.connected) return characteristic;
    if (!device) {
      device = await navigator.bluetooth.requestDevice({ acceptAllDevices: true, optionalServices: SERVICES });
      device.addEventListener('gattserverdisconnected', () => { characteristic = null; setPrinterLabel(); });
    }
    const server = await device.gatt.connect();
    for (const s of await server.getPrimaryServices()) {
      for (const ch of await s.getCharacteristics()) {
        if (ch.properties.write || ch.properties.writeWithoutResponse) { characteristic = ch; setPrinterLabel(); return ch; }
      }
    }
    throw new Error('No writable printer channel found.');
  }
  async function writeAll(ch, data, size) {
    for (let i = 0; i < data.length; i += size) {
      const chunk = data.slice(i, i + size);
      if (ch.properties.writeWithoutResponse) await ch.writeValueWithoutResponse(chunk); else await ch.writeValue(chunk);
      await new Promise((r) => setTimeout(r, 15));
    }
  }
  async function printBluetooth(r) {
    const ch = await getCharacteristic(); const data = encode(r, cols());
    try { await writeAll(ch, data, 100); } catch (_) { await writeAll(ch, data, 20); }
  }

  function printBrowser(r) {
    const area = $('#print-area'); const c = cols();
    area.className = c === 48 ? 'w-80' : 'w-58';
    area.replaceChildren(...layout(r, c).map((l) => h('div', { class: ['rl', l.a === 1 && 'rl-c', l.b && 'rl-b', l.big && 'rl-big'].filter(Boolean).join(' ') }, l.s)));
    window.print();
  }

  async function print(r, mode) {
    if (mode === 'browser' || !navigator.bluetooth) {
      if (mode !== 'browser') toast('Bluetooth printing isn’t supported here — using browser print.', 'warn');
      return printBrowser(r);
    }
    try { await printBluetooth(r); toast('Receipt sent to printer', 'ok'); }
    catch (e) {
      if (e && e.name === 'NotFoundError') return;             // chooser dismissed
      toast('Bluetooth print failed — using browser print.', 'warn'); printBrowser(r);
    }
  }

  function waText(r) {
    const lines = [`*${r.shop.name}*`, r.token ? `Order #${r.token}` : `Order ${r.ref || ''}`, r.when, ''];
    r.items.forEach((it) => lines.push(`${it.qty} x ${it.name} — ${inr(it.total)}`));
    lines.push('', `GST: ${inr(Number(r.cgst) + Number(r.sgst))}`, `*Total: ${inr(r.total)}*`);
    if (r.paid) (r.payments || []).forEach((p) => lines.push(`${p.method === 'CASH' ? 'Cash' : 'UPI'}: ${inr(p.amount)}`));
    if (r.shop.gstin) lines.push(`GSTIN: ${r.shop.gstin}`); if (r.shop.fssai) lines.push(`FSSAI: ${r.shop.fssai}`);
    if (r.shop.footer) lines.push('', r.shop.footer);
    return lines.join('\n');
  }
  const normPhone = (raw) => {
    let d = String(raw || '').replace(/\D/g, '');
    if (d.length === 12 && d.startsWith('91')) d = d.slice(2); else if (d.length === 11 && d.startsWith('0')) d = d.slice(1);
    return /^[6-9]\d{9}$/.test(d) ? d : '';
  };

  /* Receipt sheet */
  let current = null;
  const phoneEl = $('#rc-phone'), waEl = $('#rc-wa'), colsEl = $('#rc-cols');
  function updateWa() {
    if (!current || !waEl) return;
    const p = normPhone(phoneEl.value);
    waEl.hidden = !p; if (p) waEl.href = `https://wa.me/91${p}?text=${encodeURIComponent(waText(current))}`;
  }
  if (phoneEl) {
    phoneEl.addEventListener('input', updateWa);
    colsEl.value = String(cols()); colsEl.addEventListener('change', () => localStorage.setItem('printerCols', colsEl.value));
    $('#rc-bt').addEventListener('click', () => current && print(current, 'bluetooth'));
    $('#rc-browser').addEventListener('click', () => current && print(current, 'browser'));
  }
  const ReceiptUI = {
    show(r, { queued = false } = {}) {
      if (!phoneEl) return;
      current = r;
      $('#rc-status').textContent = queued ? 'Saved offline' : r.paid ? 'Paid' : 'Payment pending';
      $('#rc-token').textContent = r.token ? '#' + r.token : 'Offline';
      $('#rc-total').textContent = inr(r.total);
      $('#rc-note').textContent = queued ? 'It will sync automatically and get its token number when you’re back online.'
        : (r.payments || []).map((p) => `${p.method === 'CASH' ? 'Cash' : 'UPI'} ${inr(p.amount)}`).join(' + ');
      phoneEl.value = r.customer_phone || ''; setPrinterLabel(); updateWa(); Sheet.open('receipt-sheet');
    },
  };
  window.ReceiptPrinter = { print, layout, encode };
  window.ReceiptUI = ReceiptUI;
})();
