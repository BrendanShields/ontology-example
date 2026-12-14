// Product Graph content script. Underlines product terms on the page, shows a
// card on hover, and on a GitHub file of a mapped product shows where the file
// sits (feature > capability > service > module). Everything it draws lives in
// one shadow root, so the page's styles and ours never mix.
(async () => {
  'use strict';
  if (window.__productGraph) return;
  window.__productGraph = true;

  const idx = await loadIndex();
  const Cards = self.ProductGraphCards;
  const dark = matchMedia('(prefers-color-scheme: dark)').matches || document.documentElement.getAttribute('data-color-mode') === 'dark';
  const settings = Object.assign({ labels: true, fileBar: true, underline: true }, (await chrome.storage.sync.get('settings')).settings || {});

  // --- One shadow root for every overlay ------------------------------------
  const host = document.createElement('product-graph-overlay');
  host.style.cssText = 'all:initial;position:absolute;top:0;left:0;z-index:2147483646';
  const shadow = host.attachShadow({ mode: 'open' });
  const vars = dark
    ? '--pg-ink:#e8ebf5;--pg-mute:#9aa2b8;--pg-bg:#0d1117;--pg-zone:#161b2e;--pg-line:#2c3555;--pg-link:#8aa6ff'
    : '--pg-ink:#0b0d14;--pg-mute:#5a6072;--pg-bg:#ffffff;--pg-zone:#f3f5fc;--pg-line:#d5dcf2;--pg-link:#1240e0';
  shadow.innerHTML = `<style>${Cards.CARD_CSS.replace(':root{', '.pgvars{')}
    .pgvars{${vars}}
    .tip{position:absolute;width:460px;max-height:70vh;overflow:auto;background:var(--pg-bg);border:1px solid var(--pg-line);border-radius:12px;box-shadow:0 12px 40px #0003;padding:12px 14px;display:none}
    .tip .pg .hd h1{font-size:16px}
    .bar{position:fixed;right:16px;bottom:16px;max-width:min(560px,calc(100vw - 32px));background:var(--pg-bg);border:1px solid var(--pg-line);border-radius:12px;box-shadow:0 12px 40px #0003;font:13px/1.4 system-ui,sans-serif;color:var(--pg-ink)}
    .bar>.sum{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:8px 10px;cursor:pointer}
    .bar>.sum .logo{width:18px;height:18px;border-radius:5px;background:#1240e0;color:#fff;display:grid;place-items:center;font-size:11px;font-weight:700}
    .bar>.sum .x{margin-left:auto;background:none;border:0;color:var(--pg-mute);cursor:pointer;font-size:16px}
    .bar>.full{display:none;padding:4px 14px 12px;max-height:60vh;overflow:auto;border-top:1px solid var(--pg-line)}
    .bar.open>.full{display:block}
  </style><div class="pgvars"><div class="tip" role="dialog"></div><div class="bar" hidden></div></div>`;
  document.documentElement.appendChild(host);
  const tip = shadow.querySelector('.tip');
  const bar = shadow.querySelector('.bar');

  // --- Underlining --------------------------------------------------------
  const style = document.createElement('style');
  style.textContent = `.pg-term{text-decoration:underline dotted 1.5px;text-decoration-color:var(--pg-term-color,#1240e0);text-underline-offset:3px;cursor:help}`;
  document.head.appendChild(style);

  const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'INPUT', 'SELECT', 'NOSCRIPT', 'SVG', 'PRODUCT-GRAPH-OVERLAY']);
  const pageRepo = githubPath(location.href) || (/^https:\/\/github\.com\/([^/]+)\/([^/?#]+)/.exec(location.href) ? { repo: location.href.split('/').slice(0, 5).join('/').toLowerCase() } : null);
  const pageProject = pageRepo && projectForRepo(idx, pageRepo.repo);
  const isCode = (el) => !!el.closest('pre, code, .blob-code, .react-code-text, .react-file-line, table.highlight');
  const refKey = (r) => (r.kind === 'node' ? r.id : `${r.kind}:${r.id}`);

  function wrapTextNode(node) {
    const parent = node.parentElement;
    if (!parent || parent.closest('.pg-term, [contenteditable=""], [contenteditable=true]')) return;
    const text = node.nodeValue;
    if (!text || text.length < 4) return;
    const code = isCode(parent);
    const hits = idx.findTerms(text, { classes: code, slotKeys: code, labels: settings.labels && !code, project: pageProject });
    if (!hits.length) return;
    const frag = document.createDocumentFragment();
    let at = 0;
    for (const h of hits) {
      if (h.start > at) frag.appendChild(document.createTextNode(text.slice(at, h.start)));
      const span = document.createElement('span');
      span.className = 'pg-term';
      span.dataset.pg = refKey(h.ref);
      const c = idx.card(h.ref);
      span.style.setProperty('--pg-term-color', c ? c.color : '#1240e0');
      span.textContent = text.slice(h.start, h.end);
      frag.appendChild(span);
      at = h.end;
    }
    if (at < text.length) frag.appendChild(document.createTextNode(text.slice(at)));
    node.replaceWith(frag);
  }

  function scan(rootEl) {
    if (!settings.underline || !rootEl) return;
    const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        for (let p = n.parentElement; p; p = p.parentElement) {
          if (SKIP.has(p.tagName)) return NodeFilter.FILTER_REJECT;
          if (p.classList && p.classList.contains('pg-term')) return NodeFilter.FILTER_REJECT;
        }
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    const nodes = [];
    while (walker.nextNode() && nodes.length < 20000) nodes.push(walker.currentNode);
    nodes.forEach(wrapTextNode);
  }

  // --- The hover card -------------------------------------------------------
  const history = [];
  let hideTimer = null;
  let pinned = false;

  function refFromKey(key) {
    const m = /^(class|slot|enum|question):(.+)$/.exec(key);
    return idx.resolve(m ? m[2] : key, { project: pageProject });
  }

  function showCard(key, anchorRect, push) {
    const ref = refFromKey(key);
    if (!ref) return;
    if (push !== false) history.push(key);
    tip.innerHTML = Cards.renderCard(idx, ref, { theme: dark ? 'dark' : 'light', width: 430, canGoBack: history.length > 1, compact: true });
    // Source lines live in the graph's own repository; the browser can't open them.
    tip.querySelectorAll('[data-src]').forEach((b) => b.remove());
    tip.style.display = 'block';
    if (anchorRect) {
      const w = tip.offsetWidth;
      const h = tip.offsetHeight;
      let x = anchorRect.left + window.scrollX;
      let y = anchorRect.bottom + window.scrollY + 6;
      x = Math.min(x, window.scrollX + document.documentElement.clientWidth - w - 12);
      if (anchorRect.bottom + h + 12 > window.innerHeight && anchorRect.top > h + 12) y = anchorRect.top + window.scrollY - h - 6;
      tip.style.left = Math.max(window.scrollX + 8, x) + 'px';
      tip.style.top = y + 'px';
    }
  }
  const hide = () => { if (!pinned) { tip.style.display = 'none'; history.length = 0; } };

  document.addEventListener('mouseover', (e) => {
    const t = e.target.closest && e.target.closest('.pg-term');
    if (!t) return;
    clearTimeout(hideTimer);
    if (pinned) return;
    history.length = 0;
    showCard(t.dataset.pg, t.getBoundingClientRect());
  });
  document.addEventListener('mouseout', (e) => {
    if (e.target.closest && e.target.closest('.pg-term')) hideTimer = setTimeout(hide, 350);
  });
  tip.addEventListener('mouseenter', () => clearTimeout(hideTimer));
  tip.addEventListener('mouseleave', () => { hideTimer = setTimeout(hide, 350); });
  tip.addEventListener('click', (e) => {
    const t = e.target.closest('[data-id],[data-act],.pg-item');
    if (!t) return;
    pinned = true; // once you navigate inside the card, it stays until Escape or a click outside
    if (t.dataset.act === 'back' && history.length > 1) { history.pop(); showCard(history[history.length - 1], null, false); }
    else if (t.dataset.id) showCard(t.dataset.id, null);
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { pinned = false; hide(); } });
  document.addEventListener('mousedown', (e) => { if (pinned && !e.composedPath().includes(host)) { pinned = false; hide(); } });

  // --- Where this GitHub file sits ----------------------------------------------
  let lastUrl = '';
  function updateBar() {
    if (location.href === lastUrl) return;
    lastUrl = location.href;
    const gp = githubPath(location.href);
    const project = gp && projectForRepo(idx, gp.repo);
    const m = project && gp.path && idx.mapFile(gp.path, project);
    if (!settings.fileBar || !m) { bar.hidden = true; return; }
    const dotPill = (n, extra) => `<button class="pill" data-id="${n.id}"><b style="background:${idx.TYPE_COLOR[n.t]}"></b><span>${ProductGraph.esc(n.l)}</span>${extra ? `<small>${extra}</small>` : ''}</button>`;
    const chain = [m.features[0], m.capabilities.find((c) => c.entry) || m.capabilities[0], m.services[0]].filter(Boolean);
    bar.innerHTML = `<div class="sum pg" title="Where this path sits in ${ProductGraph.esc(idx.projects[project].title)}"><span class="logo">◆</span>${chain.map((n) => dotPill(n)).join('<span style="color:var(--pg-mute)">›</span>')}${m.owners[0] ? dotPill(m.owners[0]) : ''}${m.incidents.length ? `<small class="bad">● ${m.incidents.length} incident${m.incidents.length > 1 ? 's' : ''}</small>` : ''}<button class="x" title="Hide" data-act="close">×</button></div><div class="full">${Cards.renderFile(idx, m, gp.path, {})}</div>`;
    bar.hidden = false;
  }
  bar.addEventListener('click', (e) => {
    const t = e.target.closest('[data-id],[data-act]');
    if (t && t.dataset.act === 'close') { bar.hidden = true; return; }
    if (t && t.dataset.id) {
      e.stopPropagation();
      pinned = true;
      history.length = 0;
      const r = t.getBoundingClientRect();
      showCard(t.dataset.id, { left: r.left - 480 + r.width, bottom: r.top - 10, top: r.top - 10 });
      // Place it above the bar, inside the viewport.
      tip.style.top = Math.max(window.scrollY + 8, window.scrollY + r.top - tip.offsetHeight - 10) + 'px';
      return;
    }
    if (e.target.closest('.sum')) bar.classList.toggle('open');
  });

  // --- Keep up with GitHub's in-page navigation -----------------------------------
  scan(document.body);
  updateBar();
  let pending = new Set();
  let timer = null;
  new MutationObserver((muts) => {
    for (const m of muts) for (const n of m.addedNodes) {
      if (n.nodeType === 1 && n !== host && !n.classList.contains('pg-term')) pending.add(n);
      else if (n.nodeType === 3 && n.parentElement && !n.parentElement.classList.contains('pg-term')) pending.add(n.parentElement);
    }
    clearTimeout(timer);
    timer = setTimeout(() => {
      const batch = [...pending];
      pending = new Set();
      batch.forEach((n) => n.isConnected && scan(n));
      updateBar();
    }, 250);
  }).observe(document.body, { childList: true, subtree: true });

  chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
    if (msg && msg.type === 'pg-count') reply({ terms: document.querySelectorAll('.pg-term').length });
  });
})();
