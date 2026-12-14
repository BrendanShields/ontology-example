/* HTML for a node card and for "where this file sits", shared by the VS Code
 * panel and the browser popup. Pure strings; the host wires clicks:
 *   [data-id]   show that node / class ("class:Service", "slot:path", "question:CQ-01")
 *   [data-src]  open the line that defines it
 *   [data-act]  back | find
 * Colours come from --pg-* variables the host sets (CARD_CSS has fallbacks).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./graph-core.js'));
  else root.ProductGraphCards = factory(root.ProductGraph);
})(typeof self !== 'undefined' ? self : this, function (core) {
  'use strict';
  const esc = core.esc;
  const keyOf = (x) => (x.t === 'class' ? x.id : x.id);

  const CARD_CSS = `
:root{--pg-ink:var(--vscode-foreground,#0b0d14);--pg-mute:var(--vscode-descriptionForeground,#5a6072);--pg-bg:var(--vscode-editor-background,#fff);--pg-zone:var(--vscode-sideBar-background,#f3f5fc);--pg-line:var(--vscode-panel-border,#d5dcf2);--pg-link:var(--vscode-textLink-foreground,#1240e0);--pg-bad:#e0115f}
.pg{color:var(--pg-ink);font:13px/1.5 var(--vscode-font-family,Inter,system-ui,sans-serif);max-width:760px}
.pg button{font:inherit;color:inherit;cursor:pointer}
.pg .hd{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 10px}
.pg .hd h1{font-size:20px;line-height:1.2;margin:0;font-weight:700}
.pg .hd code{color:var(--pg-mute);font-size:11px}
.pg .hd .sp{flex:1}
.pg .tag{color:#fff;border-radius:4px;padding:1px 7px;font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;white-space:nowrap}
.pg .ghost{background:none;border:1px solid var(--pg-line);border-radius:6px;padding:3px 10px}
.pg .ghost:hover{border-color:var(--pg-link);color:var(--pg-link)}
.pg .chain{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:0 0 10px}
.pg .chain i{color:var(--pg-mute);font-style:normal}
.pg .pill{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--pg-line);background:var(--pg-bg);border-radius:999px;padding:2px 10px 2px 8px;font-size:12px;max-width:100%}
.pg .pill:hover{border-color:var(--pg-link)}
.pg .pill.self{font-weight:700;border-width:2px}
.pg .pill b{width:8px;height:8px;border-radius:50%;flex:none}
.pg .pill span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pg .pill small{color:var(--pg-mute)}
.pg .desc{color:var(--pg-mute);margin:0 0 12px;max-width:70ch}
.pg .pic{background:var(--pg-zone);border-radius:10px;padding:6px;margin:0 0 12px;overflow-x:auto}
.pg .pic svg{display:block;margin:auto;max-width:100%;height:auto}
.pg .facts{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}
.pg .fact{background:var(--pg-zone);border-radius:6px;padding:3px 8px;font-size:12px}
.pg .fact em{font-style:normal;color:var(--pg-mute);margin-right:6px}
.pg h3{font-size:10px;letter-spacing:.07em;text-transform:uppercase;color:var(--pg-mute);margin:14px 0 6px;font-weight:700}
.pg h3 span{font-weight:500}
.pg .row{display:flex;flex-wrap:wrap;gap:6px}
.pg table{border-collapse:collapse;font-size:12px}
.pg td{padding:3px 12px 3px 0;vertical-align:top}
.pg td.m{color:var(--pg-mute)}
.pg ul.ev{margin:0;padding-left:18px;color:var(--pg-mute);font-size:12px}
.pg .ladder{position:relative;margin:4px 0 14px}
.pg .rung{display:grid;grid-template-columns:96px 1fr;gap:10px;align-items:start;padding:8px 0;position:relative}
.pg .rung+.rung:before{content:"";position:absolute;left:47px;top:-8px;height:16px;border-left:2px solid var(--pg-line)}
.pg .rung>em{font-style:normal;font-size:10px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--pg-mute);text-align:center;border:1px solid var(--pg-line);border-radius:6px;padding:3px 0;background:var(--pg-bg)}
.pg .rung.file>div{font-family:var(--vscode-editor-font-family,ui-monospace,monospace);font-size:12px;padding-top:3px;word-break:break-all}
.pg .side{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px 18px}
.pg .bad{color:var(--pg-bad)}
.pg .changes{margin:0;padding:0;list-style:none;font-size:12px}
.pg .changes li{padding:3px 0;border-bottom:1px solid var(--pg-line);display:flex;gap:8px}
.pg .changes li:last-child{border:0}
.pg .changes small{color:var(--pg-mute);white-space:nowrap}
.pg .empty{color:var(--pg-mute)}
.pg .kpis{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.pg .kpi{background:var(--pg-zone);border-radius:8px;padding:6px 12px;min-width:70px}
.pg .kpi b{display:block;font-size:18px;line-height:1.1}
.pg .kpi small{color:var(--pg-mute);font-size:11px}
`;

  const pill = (it, extra) =>
    `<button class="pill${it.self ? ' self' : ''}" data-id="${esc(keyOf(it))}" title="${esc(it.t + ' · ' + it.id)}"><b style="background:${it.color || '#8a93a8'}"></b><span>${esc(it.l)}</span>${extra ? `<small>${esc(extra)}</small>` : ''}</button>`;
  const asItem = (n, idx) => ({ id: n.id, l: n.l, t: n.t, color: idx.TYPE_COLOR[n.t] });

  function header(c, opts) {
    return `<div class="hd">${opts.canGoBack ? '<button class="ghost" data-act="back" title="Back">‹</button>' : ''}<span class="tag" style="background:${c.color}">${esc(c.type)}</span><h1>${esc(c.title)}</h1><code>${esc(c.kind === 'node' ? c.id : c.kind + ':' + c.id)}</code><span class="sp"></span>${c.src ? `<button class="ghost" data-src="${esc(c.kind === 'node' ? c.id : c.kind + ':' + c.id)}">Go to definition</button>` : ''}${opts.find ? '<button class="ghost" data-act="find">Find…</button>' : ''}</div>`;
  }

  function renderCard(idx, ref, opts) {
    opts = opts || {};
    const c = idx.card(ref);
    if (!c) return '<div class="pg empty">Not in the graph.</div>';
    const h = [];
    h.push('<div class="pg">');
    h.push(header(c, opts));
    if (c.chain.length) h.push(`<nav class="chain">${c.chain.map((s) => pill(s)).join('<i>›</i>')}</nav>`);
    if (c.description) h.push(`<p class="desc">${esc(c.description)}</p>`);
    if (c.groups.length && opts.picture !== false) {
      h.push(`<div class="pic">${idx.neighbourhoodSvg(ref, { theme: opts.theme, width: opts.width || 620, maxPerGroup: 5, maxGroups: 5, background: 'transparent' })}</div>`);
    }
    const facts = c.facts;
    if (facts.length) h.push(`<div class="facts">${facts.map(([k, v]) => `<span class="fact"><em>${esc(k)}</em>${esc(v)}</span>`).join('')}</div>`);
    if (c.slots && c.slots.length) {
      h.push('<h3>Slots</h3><table>' + c.slots.map((s) => `<tr><td><code>${esc(s.name)}</code></td><td class="m">${s.required ? 'required' : 'optional'}${s.many ? ', many' : ''}</td><td>${s.range ? `<button class="pill" data-id="${esc((idx.data.classes[s.range] ? 'class:' : 'enum:') + s.range)}"><b style="background:${idx.TYPE_COLOR[s.range] || '#8a93a8'}"></b><span>${esc(s.range)}</span></button>` : '<span class="m">text</span>'}</td></tr>`).join('') + '</table>');
    }
    if (c.values) h.push('<h3>Values</h3><table>' + c.values.map((v) => `<tr><td><code>${esc(v.name)}</code></td><td class="m">${esc(v.d || '')}</td></tr>`).join('') + '</table>');
    // Compact (a hover): the picture already shows the links.
    const showGroups = !(opts.compact && c.groups.length && opts.picture !== false && c.kind === 'node');
    for (const g of showGroups ? c.groups : []) {
      const items = g.items.slice(0, 60);
      h.push(`<h3>${esc(g.rel)} <span>· ${g.total}</span></h3><div class="row">${items.map((i) => pill(i)).join('')}${g.total > items.length ? `<span class="empty">+${g.total - items.length} more</span>` : ''}</div>`);
    }
    if (!showGroups) h.push(`<p class="empty">Click any name to follow it.</p>`);
    if (!opts.compact && c.evidence && c.evidence.length) h.push(`<h3>Evidence</h3><ul class="ev">${c.evidence.map((e) => `<li><code>${esc(e)}</code></li>`).join('')}</ul>`);
    h.push('</div>');
    return h.join('');
  }

  /** The file's place in the product as a ladder: feature, capability, service, module, file. */
  function renderFile(idx, m, rel, opts) {
    opts = opts || {};
    if (!m) return `<div class="pg"><p class="empty">${esc(rel)} is not in a module the graph knows.</p></div>`;
    const it = (n, extra) => pill(asItem(n, idx), extra);
    const rung = (label, html, cls) => `<div class="rung${cls ? ' ' + cls : ''}"><em>${label}</em><div class="row">${html}</div></div>`;
    const h = ['<div class="pg">'];
    h.push(`<div class="hd">${opts.canGoBack ? '<button class="ghost" data-act="back">‹</button>' : ''}<span class="tag" style="background:#5a6072">file</span><h1>${esc(rel.split('/').pop())}</h1><code>${esc((idx.projects[m.project] || {}).title || m.project)}</code></div>`);
    const kpis = [
      [m.capabilities.length, 'capabilities'],
      [m.dependsOn.length, 'depends on'],
      [m.neededBy.length, 'needed by'],
      [m.changes.length, 'changes'],
      [m.incidents.length, 'incidents', m.incidents.length ? 'bad' : ''],
    ];
    h.push(`<div class="kpis">${kpis.map(([v, k, cls]) => `<div class="kpi"><b class="${cls || ''}">${v}</b><small>${k}</small></div>`).join('')}</div>`);
    h.push('<div class="ladder">');
    if (m.features.length) h.push(rung('Feature', m.features.map((f) => it(f)).join('')));
    if (m.capabilities.length) h.push(rung('Capability', m.capabilities.map((c) => it(c, c.entry ? 'entry' : '')).join('')));
    if (m.services.length) h.push(rung('Service', m.services.map((s) => it(s, (s.a || {}).language || '')).join('')));
    if (m.module) h.push(rung('Module', it(m.module)));
    h.push(`<div class="rung file"><em>File</em><div>${esc(rel)}${m.lines ? ` <span class="empty">· ${m.lines} lines</span>` : ''}</div></div>`);
    h.push('</div>');
    h.push('<div class="side">');
    const block = (title, html) => `<div><h3>${title}</h3>${html}</div>`;
    if (m.owners.length) h.push(block('Owners', `<div class="row">${m.owners.map((o) => it(o)).join('')}</div>${m.ownerRule ? `<p class="empty">rule <code>${esc((m.ownerRule.a || {}).path_pattern || '')}</code></p>` : ''}`));
    if (m.dependsOn.length) h.push(block('Depends on', `<div class="row">${m.dependsOn.map((s) => it(s)).join('')}</div>`));
    if (m.neededBy.length) h.push(block('Needed by', `<div class="row">${m.neededBy.map((s) => it(s)).join('')}</div>`));
    if (m.incidents.length) h.push(block('<span class="bad">Incidents</span>', `<div class="row">${m.incidents.map((s) => it(s)).join('')}</div>`));
    h.push('</div>');
    if (m.evidence && m.evidence.length) h.push(`<h3>Evidence in this file</h3><div class="row">${m.evidence.map((e) => it(e.node, 'line ' + e.line)).join('')}</div>`);
    if (m.changes.length) {
      h.push(`<h3>Changes to this module <span>· ${m.changes.length}</span></h3><ul class="changes">${m.changes.slice(0, 8).map((ch) => `<li><small>${esc(((ch.a || {}).change_kind) || '')}</small><button class="pill" data-id="${esc(ch.id)}" style="border:0;padding:0;background:none"><span>${esc(ch.l)}</span></button></li>`).join('')}</ul>`);
    }
    h.push('</div>');
    return h.join('');
  }

  /** A whole VS Code webview page. */
  function pageShell(body, opts) {
    return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline' ${opts.csp}; img-src data: ${opts.csp}; script-src 'nonce-${opts.nonce}';">
<meta name="viewport" content="width=device-width,initial-scale=1"><style>${CARD_CSS}body{padding:14px 18px}</style></head>
<body>${body}<script nonce="${opts.nonce}">
const vs = acquireVsCodeApi();
document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-id],[data-src],[data-act],.pg-item');
  if (!t) return;
  if (t.dataset.src) vs.postMessage({type: 'source', id: t.dataset.src});
  else if (t.dataset.act) vs.postMessage({type: t.dataset.act});
  else if (t.dataset.id) vs.postMessage({type: 'show', id: t.dataset.id});
});
</script></body></html>`;
  }

  return { CARD_CSS, renderCard, renderFile, pageShell };
});
