'use strict';
(async () => {
  const idx = await loadIndex();
  const Cards = ProductGraphCards;
  // Card styles; popup.css sets the colours, so drop the core's VS Code defaults.
  const style = document.createElement('style');
  style.textContent = Cards.CARD_CSS.replace(/:root\{[^}]*\}/, '');
  document.head.appendChild(style);
  const dark = matchMedia('(prefers-color-scheme: dark)').matches;
  const $ = (s) => document.querySelector(s);
  const q = $('#q');
  const results = $('#results');
  const card = $('#card');
  const here = $('#here');
  const history = [];
  let typeFilter = null;
  let selected = 0;

  const s = idx.stats();
  $('#stats').textContent = `${s.nodes} nodes · ${s.classes} classes · ${Object.keys(idx.projects).length} products`;

  // Type chips: the shape of the graph at a glance, and a filter.
  const order = ['Feature', 'Capability', 'Service', 'Module', 'Owner', 'Incident', 'class'];
  $('#types').innerHTML = order.map((t) => {
    const n = t === 'class' ? s.classes : s.byType[t] || 0;
    const col = t === 'class' ? ProductGraph.KIND_COLOR.class : idx.TYPE_COLOR[t];
    return n ? `<button data-type="${t}" aria-pressed="false"><b style="background:${col}"></b>${t === 'class' ? 'Classes' : t.replace(/y$/, 'ie') + 's'} <small>${n}</small></button>` : '';
  }).join('');
  $('#types').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    typeFilter = typeFilter === b.dataset.type ? null : b.dataset.type;
    for (const x of $('#types').children) x.setAttribute('aria-pressed', String(x.dataset.type === typeFilter));
    list();
  });

  const keyOf = (r) => (r.kind === 'node' ? r.id : `${r.kind}:${r.id}`);
  const colorOf = (r) => (r.kind === 'node' ? idx.TYPE_COLOR[r.type] : ProductGraph.KIND_COLOR[r.kind]);

  function list() {
    card.hidden = true;
    results.hidden = false;
    let rs;
    if (typeFilter && !q.value.trim()) {
      rs = typeFilter === 'class'
        ? Object.entries(idx.data.classes).map(([k, v]) => ({ kind: 'class', id: k, item: v, label: k, type: 'class' }))
        : idx.data.nodes.filter((n) => n.t === typeFilter).map((n) => ({ kind: 'node', id: n.id, item: n, label: n.l, type: n.t }));
    } else {
      rs = idx.search(q.value, 80).filter((r) => !typeFilter || r.type === typeFilter);
    }
    selected = 0;
    results.innerHTML = rs.slice(0, 80).map((r, i) => `<li role="option" data-key="${ProductGraph.esc(keyOf(r))}" aria-selected="${i === 0}"><b style="background:${colorOf(r)}"></b><span>${ProductGraph.esc(r.label)}</span><small>${ProductGraph.esc(r.type)}${r.kind === 'node' ? ' · ' + (r.item.g || []).map((g) => (idx.projects[g] || {}).title || g).join(', ') : ''}</small></li>`).join('') || '<li><span class="empty">Nothing matches.</span></li>';
  }

  function refFromKey(key) {
    const m = /^(class|slot|enum|question):(.+)$/.exec(key);
    return idx.resolve(m ? m[2] : key);
  }

  function show(key, push) {
    const ref = refFromKey(key);
    if (!ref) return;
    if (push !== false) history.push(key);
    card.innerHTML = Cards.renderCard(idx, ref, { theme: dark ? 'dark' : 'light', width: 490, canGoBack: true });
    card.querySelectorAll('[data-src]').forEach((b) => b.remove());
    card.hidden = false;
    results.hidden = true;
    card.scrollTop = 0;
  }

  results.addEventListener('click', (e) => { const li = e.target.closest('li[data-key]'); if (li) show(li.dataset.key); });
  card.addEventListener('click', (e) => {
    const t = e.target.closest('[data-id],[data-act],.pg-item');
    if (!t) return;
    if (t.dataset.act === 'back') {
      history.pop();
      if (history.length) show(history[history.length - 1], false);
      else list();
    } else if (t.dataset.id) show(t.dataset.id);
  });
  q.addEventListener('input', () => { history.length = 0; list(); });
  q.addEventListener('keydown', (e) => {
    const items = [...results.querySelectorAll('li[data-key]')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      selected = Math.max(0, Math.min(items.length - 1, selected + (e.key === 'ArrowDown' ? 1 : -1)));
      items.forEach((li, i) => li.setAttribute('aria-selected', String(i === selected)));
      items[selected] && items[selected].scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter' && items[selected]) show(items[selected].dataset.key);
  });

  // The open tab: if it is a GitHub file of a mapped product, say where it sits.
  let tab = null;
  try { [tab] = await chrome.tabs.query({ active: true, currentWindow: true }); } catch (e) { /* preview outside an extension */ }
  const gp = tab && githubPath(tab.url);
  const project = gp && projectForRepo(idx, gp.repo);
  const m = project && gp.path && idx.mapFile(gp.path, project);
  if (m) {
    here.innerHTML = `<h2>This page · ${ProductGraph.esc(idx.projects[project].title)}</h2>` + Cards.renderFile(idx, m, gp.path, {}).replace('<div class="pg">', '<div class="pg compact">');
    here.hidden = false;
    here.addEventListener('click', (e) => { const t = e.target.closest('[data-id]'); if (t) show(t.dataset.id); });
  }

  $('#highlight').addEventListener('click', async () => {
    if (!tab) return;
    try {
      await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['data/terms.js', 'lib/graph-core.js', 'lib/card-html.js', 'shared.js', 'content.js'] });
      $('#highlight').textContent = 'Highlighted';
    } catch (err) {
      $('#highlight').textContent = 'Not allowed on this page';
    }
  });

  list();
})();
