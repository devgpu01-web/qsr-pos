/* Owner menu editor: items, categories, add-ons. Everything is validated again on the server. */
(() => {
  'use strict';
  const { $, $$, h, inr, api, toast, Sheet, vegDot } = window.App;
  const root = $('#mm-root'); if (!root) return;
  let { cats, items, mods } = JSON.parse($('#mm-data').textContent);
  const st = { q: '', cat: '', show: 'all' };
  const catName = (id) => (cats.find((c) => c.id === id) || { name: '—' }).name;
  const upsert = (arr, o) => { const i = arr.findIndex((x) => x.id === o.id); if (i < 0) arr.push(o); else arr[i] = o; };

  async function post(url, body) {
    try { return await api(url, { body }); } catch (_) { toast('This needs an internet connection.', 'warn'); return null; }
  }
  function fillCats() {
    const sel = $('#mm-cat'); sel.replaceChildren(h('option', { value: '' }, 'All categories'), ...cats.map((c) => h('option', { value: c.id }, c.name + (c.active ? '' : ' (hidden)')))); sel.value = st.cat;
  }
  function render() {
    const q = st.q.trim().toLowerCase();
    const list = items.filter((i) => (!q || i.name.toLowerCase().includes(q)) && (!st.cat || String(i.cat) === st.cat)
      && (st.show === 'all' || (st.show === 'shown') === i.active));
    $('#mm-count').textContent = `Showing ${list.length} of ${items.length} items`;
    $('#mm-list').replaceChildren(...(list.length ? list.map((i) => h('div', { class: 'card flex items-center gap-3 p-3.5' + (i.active ? '' : ' opacity-60') },
      vegDot(i.veg),
      h('div', { class: 'min-w-0 flex-1' }, h('p', { class: 'truncate font-medium' }, i.name),
        h('p', { class: 'text-sm text-ink-2' }, `${catName(i.cat)} · ${i.mods.length} add-on${i.mods.length === 1 ? '' : 's'}`)),
      !i.active ? h('span', { class: 'pill pill-mute' }, 'Hidden') : !i.in_stock ? h('span', { class: 'pill pill-bad' }, 'Out') : null,
      h('p', { class: 'w-16 text-right font-semibold' }, inr(i.price)),
      h('button', { type: 'button', class: 'btn btn-secondary h-11', onclick: () => openItem(i) }, 'Edit')))
      : [h('p', { class: 'py-16 text-center text-ink-2' }, items.length ? 'Nothing matches.' : 'No items yet. Tap New item.')]));
  }
  $('#mm-q').addEventListener('input', (e) => { st.q = e.target.value; render(); });
  $('#mm-cat').addEventListener('change', (e) => { st.cat = e.target.value; render(); });
  $$('[data-show]', root).forEach((b) => b.addEventListener('click', () => { st.show = b.dataset.show; $$('[data-show]', root).forEach((x) => x.setAttribute('aria-pressed', String(x === b))); render(); }));

  /* ---------- item sheet ---------- */
  let cur = null, veg = true; const sel = new Set(); const err = $('#mi-error'); const fail = (m) => { err.textContent = m; err.hidden = false; };
  const setVeg = (v) => { veg = v; $$('[data-veg]').forEach((b) => b.setAttribute('aria-pressed', String((b.dataset.veg === '1') === v))); };
  $$('[data-veg]').forEach((b) => b.addEventListener('click', () => setVeg(b.dataset.veg === '1')));
  function openItem(i) {
    cur = i || null; err.hidden = true; sel.clear(); (i ? i.mods : []).forEach((m) => sel.add(m));
    $('#mi-title').textContent = i ? 'Edit item' : 'New item'; $('#mi-name').value = i ? i.name : ''; $('#mi-price').value = i ? i.price : '';
    const active = cats.filter((c) => c.active || (i && c.id === i.cat));
    $('#mi-cat').replaceChildren(...active.map((c) => h('option', { value: c.id }, c.name))); $('#mi-cat').value = i ? i.cat : (st.cat || (active[0] && active[0].id));
    setVeg(i ? i.veg : true); $('#mi-active').checked = i ? i.active : true;
    $('#mi-mods').replaceChildren(...(mods.filter((m) => m.active).length ? mods.filter((m) => m.active).map((m) => h('button', {
      type: 'button', class: 'chip', 'aria-pressed': String(sel.has(m.id)),
      onclick: (e) => { sel.has(m.id) ? sel.delete(m.id) : sel.add(m.id); e.currentTarget.setAttribute('aria-pressed', String(sel.has(m.id))); },
    }, `${m.name}${Number(m.price) > 0 ? ' +' + inr(m.price) : ''}`)) : [h('p', { class: 'text-sm text-ink-2' }, 'No add-ons yet — create them under Add-ons.')]));
    Sheet.open('item-sheet'); setTimeout(() => $('#mi-name').focus(), 80);
  }
  $('#mm-new').addEventListener('click', () => { if (!cats.some((c) => c.active)) { toast('Add a category first.', 'warn'); return openList('cats'); } openItem(null); });
  $('#item-form').addEventListener('submit', async (e) => {
    e.preventDefault(); err.hidden = true;
    const name = $('#mi-name').value.trim(), price = $('#mi-price').value.trim();
    if (name.length < 2) return fail('Give the item a name.');
    if (!(parseFloat(price) >= 0)) return fail('Enter a price.');
    const r = await post(root.dataset.itemUrl, { id: cur && cur.id, name, price, category: $('#mi-cat').value, is_veg: veg, is_active: $('#mi-active').checked, modifiers: [...sel] });
    if (!r) return; if (!r.ok) return fail((r.data && r.data.error) || 'Couldn’t save.');
    upsert(items, r.data.item); render(); Sheet.close('item-sheet'); toast(`${r.data.item.name} saved`, 'ok');
  });

  /* ---------- categories / add-ons sheets ---------- */
  function openList(kind) {
    const isCat = kind === 'cats'; const url = isCat ? root.dataset.catUrl : root.dataset.modUrl;
    $('#ls-title').textContent = isCat ? 'Categories' : 'Add-ons (extra cheese, combos…)';
    const rowFor = (o) => {
      const name = h('input', { class: 'field min-w-0 flex-1', value: o.name, maxlength: 60, placeholder: isCat ? 'Category name' : 'Add-on name', 'aria-label': 'Name' });
      const price = isCat ? null : h('input', { class: 'field !w-24', value: o.price || '', inputmode: 'decimal', placeholder: '₹ extra', 'aria-label': 'Extra price' });
      const active = h('input', { type: 'checkbox', class: 'h-5 w-5 rounded', checked: o.active !== false, 'aria-label': 'Shown' });
      const row = h('div', { class: 'flex items-center gap-2' }, name, price, h('label', { class: 'flex min-h-[44px] items-center', title: 'Shown' }, active),
        h('button', { type: 'button', class: 'btn btn-secondary h-11', onclick: async () => {
          const body = { id: o.id, name: name.value, is_active: active.checked }; if (!isCat) body.price = price.value || '0';
          const r = await post(url, body); if (!r) return;
          if (!r.ok) return toast((r.data && r.data.error) || 'Couldn’t save.', 'bad');
          const saved = isCat ? r.data.cat : r.data.mod; upsert(isCat ? cats : mods, saved); o.id = saved.id; fillCats(); render(); toast('Saved', 'ok');
        } }, 'Save'));
      return row;
    };
    const blank = isCat ? { name: '', active: true } : { name: '', price: '', active: true };
    $('#ls-rows').replaceChildren(h('p', { class: 'text-xs text-ink-2' }, 'New entry'), rowFor(blank), h('p', { class: 'pt-2 text-xs text-ink-2' }, 'Existing — untick to hide'), ...(isCat ? cats : mods).map((o) => rowFor({ ...o })));
    Sheet.open('list-sheet');
  }
  $('#mm-cats').addEventListener('click', () => openList('cats'));
  $('#mm-addons').addEventListener('click', () => openList('mods'));
  $('#list-sheet').addEventListener('sheet:close', () => { fillCats(); render(); });
  fillCats(); render();
})();
