/* Recipe builder: what one portion (or add-on) uses. */
(() => {
  'use strict';
  const { $, h, api, toast, icon } = window.App;
  const root = $('#rec-root'); if (!root) return;
  const data = JSON.parse($('#recipe-data').textContent);
  const mats = data.materials; const byId = Object.fromEntries(mats.map((m) => [m.id, m]));
  const missing = () => data.items.filter((i) => !i.lines.length).length;
  const st = { q: '', missing: false }; const cards = [];
  function note() { $('#rec-missing-n').textContent = missing(); filter(); }
  function filter() {
    const q = st.q.trim().toLowerCase(); let shown = 0;
    cards.forEach(({ el, obj }) => { const ok = (!q || obj.name.toLowerCase().includes(q)) && (!st.missing || !obj.lines.length); el.hidden = !ok; if (ok) shown++; });
    $('#rec-none').hidden = shown > 0; $('#rec-count').textContent = `Showing ${shown} of ${cards.length}`;
  }
  $('#rec-q').addEventListener('input', (e) => { st.q = e.target.value; filter(); });
  $('#rec-missing-chip').addEventListener('click', (e) => { st.missing = !st.missing; e.currentTarget.setAttribute('aria-pressed', String(st.missing)); filter(); });
  if (!mats.length) { root.append(h('p', { class: 'rounded-xl bg-info-tint p-3 text-sm text-info' }, 'Add raw materials on the Stock screen first, then come back here.')); }

  function build(kind, obj) {
    let lines = obj.lines.map((l) => ({ ...l }));
    const status = h('span', { class: 'pill' }); const body = h('div', { class: 'space-y-2 border-t border-hair p-4' });
    const paintStatus = () => { status.className = 'pill ' + (obj.lines.length ? 'pill-ok' : 'pill-warn'); status.textContent = obj.lines.length ? `${obj.lines.length} ingredient${obj.lines.length === 1 ? '' : 's'}` : 'No recipe'; };
    function rowEl(l) {
      const unit = h('span', { class: 'w-8 flex-none text-sm text-ink-2' }, l.material && byId[l.material] ? byId[l.material].unit : '');
      const sel = h('select', { class: 'field min-w-0 flex-1', 'aria-label': 'Material' }, h('option', { value: '' }, 'Choose material…'), mats.map((m) => h('option', { value: m.id }, m.name)));
      sel.value = l.material || '';
      sel.onchange = () => { l.material = sel.value ? Number(sel.value) : null; unit.textContent = l.material ? byId[l.material].unit : ''; };
      const qty = h('input', { class: 'field !w-24', inputmode: 'decimal', placeholder: 'Qty', 'aria-label': 'Quantity per portion', value: l.qty || '' });
      qty.oninput = () => { l.qty = qty.value; };
      const el = h('div', { class: 'flex items-center gap-2' }, sel, qty, unit,
        h('button', { type: 'button', class: 'icon-btn', 'aria-label': 'Remove ingredient', onclick: () => { lines = lines.filter((x) => x !== l); el.remove(); } }, icon('x')));
      return el;
    }
    const rows = h('div', { class: 'space-y-2' }, lines.map(rowEl));
    const add = h('button', { type: 'button', class: 'btn-quiet', onclick: () => { const l = { material: null, qty: '' }; lines.push(l); rows.append(rowEl(l)); } }, '+ Add ingredient');
    const save = h('button', { type: 'button', class: 'btn btn-primary h-11', onclick: async () => {
      const clean = lines.filter((l) => l.material || l.qty);
      if (clean.some((l) => !l.material || !(parseFloat(l.qty) > 0))) return toast('Every row needs a material and a quantity.', 'bad');
      let r; try { r = await api(root.dataset.url, { body: { type: kind, id: obj.id, lines: clean.map((l) => ({ material: l.material, qty: String(parseFloat(l.qty)) })) } }); }
      catch (_) { return toast('This needs an internet connection.', 'warn'); }
      if (!r.ok) return toast((r.data && r.data.error) || 'Couldn’t save.', 'bad');
      obj.lines = clean.map((l) => ({ ...l })); lines = clean.map((l) => ({ ...l })); rows.replaceChildren(...lines.map(rowEl)); paintStatus(); note(); toast(`${obj.name} saved`, 'ok');
    } }, 'Save recipe');
    body.append(rows, h('div', { class: 'flex items-center justify-between pt-1' }, add, save));
    paintStatus();
    const el = h('details', { class: 'card overflow-hidden' },
      h('summary', { class: 'flex min-h-[56px] cursor-pointer list-none items-center justify-between gap-3 px-4' },
        h('div', { class: 'min-w-0' }, h('p', { class: 'truncate font-medium' }, obj.name), obj.cat ? h('p', { class: 'text-xs text-ink-2' }, obj.cat) : null), status), body);
    cards.push({ el, obj }); return el;
  }
  $('#rec-items').replaceChildren(...data.items.map((i) => build('item', i)));
  $('#rec-mods').replaceChildren(...(data.mods.length ? data.mods.map((m) => build('modifier', m)) : [h('p', { class: 'text-sm text-ink-2' }, 'No add-ons yet.')]));
  note();
})();
