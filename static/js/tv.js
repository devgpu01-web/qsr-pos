/* TV board: pulse tokens that just turned ready. Double-click for full screen. */
(() => {
  'use strict';
  const tv = document.getElementById('tv'); if (!tv) return;
  let seen = null;
  function scan() {
    const tokens = [...tv.querySelectorAll('.tv-token-ready')];
    if (seen) tokens.forEach((t) => { if (!seen.has(t.dataset.token)) t.classList.add('fresh'); });
    seen = new Set(tokens.map((t) => t.dataset.token));
  }
  scan(); document.body.addEventListener('htmx:afterSwap', scan);
})();
