// Product Graph for VS Code. Reads ext/terms.json (pg/term_index.py) and, when
// present, projects/<name>/map/files.json (pg/repomap.py). Everything else is in
// lib/graph-core.js, which the browser extension shares.
'use strict';

const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const { createIndex, esc } = require('./lib/graph-core.js');
const { renderCard, renderFile, pageShell } = require('./lib/card-html.js');

/** @type {ReturnType<typeof createIndex> | null} */
let idx = null;
let root = null; // the product-graph folder that holds terms.json's ext/
let termsPath = null;
const projectCache = new Map();
const emitter = new vscode.EventEmitter();
const onIndex = emitter.event;
let output;

// --- Loading -------------------------------------------------------------

async function findTerms() {
  const configured = vscode.workspace.getConfiguration('productGraph').get('termsFile');
  if (configured) {
    for (const f of vscode.workspace.workspaceFolders || []) {
      const p = path.isAbsolute(configured) ? configured : path.join(f.uri.fsPath, configured);
      if (fs.existsSync(p)) return p;
    }
    if (path.isAbsolute(configured) && fs.existsSync(configured)) return configured;
  }
  const found = await vscode.workspace.findFiles('**/ext/terms.json', '**/node_modules/**', 5);
  return found.length ? found[0].fsPath : null;
}

async function load() {
  termsPath = await findTerms();
  if (!termsPath) {
    idx = null;
    root = null;
    emitter.fire();
    return;
  }
  try {
    const data = JSON.parse(fs.readFileSync(termsPath, 'utf8'));
    idx = createIndex(data);
    root = path.dirname(path.dirname(termsPath));
    for (const p of Object.keys(data.projects || {})) {
      const m = path.join(root, 'projects', p, 'map', 'files.json');
      if (fs.existsSync(m)) {
        try { idx.attachRepoMap(p, JSON.parse(fs.readFileSync(m, 'utf8'))); } catch (e) { output.appendLine(`repo map ${m}: ${e.message}`); }
      }
    }
    projectCache.clear();
    const s = idx.stats();
    output.appendLine(`Loaded ${s.nodes} nodes, ${s.edges} edges, ${s.classes} classes from ${termsPath}`);
  } catch (e) {
    idx = null;
    output.appendLine(`Could not read ${termsPath}: ${e.message}`);
  }
  emitter.fire();
}

// --- Which project a file belongs to ---------------------------------------

function gitRemote(folder) {
  try {
    const cfg = fs.readFileSync(path.join(folder, '.git', 'config'), 'utf8');
    const m = cfg.match(/\[remote "origin"\][^[]*?url\s*=\s*(\S+)/);
    if (!m) return null;
    return m[1].replace(/^git@github\.com:/, 'https://github.com/').replace(/\.git$/, '').toLowerCase();
  } catch { return null; }
}

function detectProject(folder) {
  if (projectCache.has(folder)) return projectCache.get(folder);
  let found = null;
  const map = vscode.workspace.getConfiguration('productGraph').get('repositories') || {};
  for (const [k, v] of Object.entries(map)) if (k === folder || k === path.basename(folder)) found = v;
  const projects = idx.projects;
  if (!found) {
    const remote = gitRemote(folder);
    if (remote) for (const [p, info] of Object.entries(projects)) if (info.repository && remote.endsWith(info.repository.toLowerCase().replace(/^https?:\/\//, '').replace(/\.git$/, ''))) found = p;
  }
  if (!found) {
    let best = 0;
    for (const p of Object.keys(projects)) {
      const mods = idx.data.nodes.filter((n) => n.t === 'Module' && (n.g || []).includes(p) && n.a && n.a.path);
      const hit = mods.filter((n) => fs.existsSync(path.join(folder, n.a.path))).length;
      if (mods.length && hit / mods.length > 0.5 && hit > best) { best = hit; found = p; }
    }
  }
  projectCache.set(folder, found);
  return found;
}

/** {project, rel} for a document that is part of a mapped product repository, or null. */
function fileContext(uri) {
  if (!idx || uri.scheme !== 'file') return null;
  const folder = vscode.workspace.getWorkspaceFolder(uri);
  if (!folder) return null;
  // Walk up from the file to the nearest folder that maps to a project (handles
  // product checkouts nested inside a bigger workspace, e.g. /tmp/otel opened as one).
  let dir = path.dirname(uri.fsPath);
  const top = folder.uri.fsPath;
  while (dir.startsWith(top)) {
    if (fs.existsSync(path.join(dir, '.git')) || dir === top) {
      const project = detectProject(dir);
      if (project) return { project, rel: path.relative(dir, uri.fsPath).split(path.sep).join('/'), repoRoot: dir };
      if (dir === top) break;
    }
    const up = path.dirname(dir);
    if (up === dir) break;
    dir = up;
  }
  return null;
}

// --- Matching in a document -------------------------------------------------

function matchOptions(doc) {
  const lang = doc.languageId;
  const labels = vscode.workspace.getConfiguration('productGraph').get('matchLabels');
  const ontologyish = ['yaml', 'turtle', 'sparql', 'markdown', 'plaintext', 'json'].includes(lang) || /\.(ttl|rq|shacl)$/.test(doc.fileName);
  const insideGraph = root && doc.uri.fsPath.startsWith(root);
  return {
    classes: ontologyish || insideGraph,
    slotKeys: lang === 'yaml',
    labels: labels === 'always' || (labels === 'markdown' && lang === 'markdown'),
  };
}

function termAt(doc, pos) {
  if (!idx) return null;
  const line = doc.lineAt(pos.line).text;
  const hits = idx.findTerms(line, matchOptions(doc));
  return hits.find((h) => pos.character >= h.start && pos.character <= h.end) || null;
}

// --- Hover ---------------------------------------------------------------

const cmd = (name, args) => `command:${name}?${encodeURIComponent(JSON.stringify(args))}`;
const typeTag = (c) => `<span style="color:#ffffff;background-color:${c.color};">&nbsp;${esc(c.type.toUpperCase())}&nbsp;</span>`;
const dot = (color) => `<span style="color:${color};">●</span>`;
const refKey = (ref) => (ref.kind === 'node' ? ref.id : `${ref.kind}:${ref.id}`);

function svgDataUri(ref) {
  const dark = [vscode.ColorThemeKind.Dark, vscode.ColorThemeKind.HighContrast].includes(vscode.window.activeColorTheme.kind);
  const svg = idx.neighbourhoodSvg(ref, { theme: dark ? 'dark' : 'light', width: 480, maxPerGroup: 3, maxGroups: 3, background: dark ? '#1e1e1e' : '#ffffff' });
  return 'data:image/svg+xml;base64,' + Buffer.from(svg).toString('base64');
}

function hoverMarkdown(ref) {
  const c = idx.card(ref);
  const md = new vscode.MarkdownString('', true);
  md.supportHtml = true;
  md.isTrusted = { enabledCommands: ['productGraph.show', 'productGraph.openSource', 'productGraph.find'] };
  md.appendMarkdown(`${typeTag(c)} **${esc(c.title)}** &nbsp;\`${c.kind === 'node' ? c.id : c.kind + ' ' + c.id}\`\n\n`);
  if (c.chain.length) {
    md.appendMarkdown(c.chain.map((s) => `${dot(s.color)} ${s.self ? `**${esc(s.l)}**` : `[${esc(s.l)}](${cmd('productGraph.show', s.id)})`}`).join(' &nbsp;›&nbsp; ') + '\n\n');
  }
  if (c.description) md.appendMarkdown(`*${esc(c.description)}*\n\n`);
  const showPicture = vscode.workspace.getConfiguration('productGraph').get('hoverPicture');
  if (showPicture && c.kind === 'node' && c.groups.length) md.appendMarkdown(`![neighbourhood](${svgDataUri(ref)})\n\n`);
  if (c.slots && c.slots.length) {
    md.appendMarkdown(c.slots.map((s) => `\`${s.name}${s.required ? '' : '?'}${s.many ? '*' : ''}\` → ${s.range ? `[${esc(s.range)}](${cmd('productGraph.show', 'class:' + s.range)})` : 'string'}`).join(' · ') + '\n\n');
  }
  if (c.values) md.appendMarkdown(c.values.map((v) => `\`${esc(v.name)}\`${v.d ? ' ' + esc(v.d) : ''}`).join('  \n') + '\n\n');
  const facts = c.facts.filter(([k]) => k !== 'origin' || c.kind === 'node');
  if (facts.length) md.appendMarkdown(facts.map(([k, v]) => `<span style="color:#8a93a8;">${esc(k)}</span> ${esc(v)}`).join(' &nbsp;·&nbsp; ') + '\n\n');
  if (!(showPicture && c.kind === 'node')) {
    for (const g of c.groups.slice(0, 4)) {
      md.appendMarkdown(`**${esc(g.rel)}** ` + g.items.slice(0, 6).map((i) => `${dot(i.color)} [${esc(i.l)}](${cmd('productGraph.show', i.id)})`).join(' ') + (g.total > 6 ? ` +${g.total - 6}` : '') + '\n\n');
    }
  }
  const links = [`[Open card](${cmd('productGraph.show', refKey(ref))})`];
  if (c.src) links.push(`[Go to definition](${cmd('productGraph.openSource', refKey(ref))})`);
  md.appendMarkdown('---\n\n' + links.join(' &nbsp;·&nbsp; '));
  return md;
}

// --- Navigation ------------------------------------------------------------

function refFromKey(key) {
  if (!idx || !key) return null;
  if (key.startsWith('class:')) return idx.resolve(key.slice(6)) || null;
  if (key.startsWith('slot:')) return idx.resolve(key.slice(5));
  if (key.startsWith('enum:')) return idx.resolve(key.slice(5));
  if (key.startsWith('question:')) return idx.resolve(key.slice(9));
  return idx.resolve(key);
}

function sourceLocation(ref) {
  const c = idx.card(ref);
  if (!c || !c.src || !c.src.file || !root) return null;
  const file = path.join(root, c.src.file);
  if (!fs.existsSync(file)) return null;
  return new vscode.Location(vscode.Uri.file(file), new vscode.Position(Math.max(0, (c.src.line || 1) - 1), 0));
}

async function openSource(key) {
  const ref = refFromKey(key);
  const loc = ref && sourceLocation(ref);
  if (!loc) return vscode.window.showInformationMessage('No source line for this node.');
  const doc = await vscode.workspace.openTextDocument(loc.uri);
  await vscode.window.showTextDocument(doc, { selection: new vscode.Range(loc.range.start, loc.range.start) });
}

// --- The card panel ---------------------------------------------------------

let panel = null;
const history = [];

function showPanel(view) {
  if (!idx) return;
  if (!panel) {
    panel = vscode.window.createWebviewPanel('productGraph.card', 'Product graph', { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true }, { enableScripts: true, enableCommandUris: false });
    panel.onDidDispose(() => { panel = null; history.length = 0; });
    panel.webview.onDidReceiveMessage((m) => {
      if (m.type === 'show') showKey(m.id);
      else if (m.type === 'source') openSource(m.id);
      else if (m.type === 'back' && history.length > 1) { history.pop(); render(history[history.length - 1]); }
      else if (m.type === 'find') vscode.commands.executeCommand('productGraph.find');
    });
  }
  const last = history[history.length - 1];
  if (!last || JSON.stringify(last) !== JSON.stringify(view)) history.push(view);
  if (history.length > 50) history.shift();
  render(view);
  panel.reveal(undefined, true);
}

function render(view) {
  const dark = [vscode.ColorThemeKind.Dark, vscode.ColorThemeKind.HighContrast].includes(vscode.window.activeColorTheme.kind);
  const nonce = Math.random().toString(36).slice(2);
  let body = '';
  let title = 'Product graph';
  if (view.kind === 'ref') {
    const ref = refFromKey(view.key);
    if (!ref) return;
    const c = idx.card(ref);
    title = c.title;
    body = renderCard(idx, ref, { theme: dark ? 'dark' : 'light', canGoBack: history.length > 1 });
  } else if (view.kind === 'file') {
    const m = idx.mapFile(view.rel, view.project);
    title = path.basename(view.rel);
    body = renderFile(idx, m, view.rel, { canGoBack: history.length > 1 });
  }
  panel.title = `◆ ${title}`;
  panel.webview.html = pageShell(body, { nonce, csp: panel.webview.cspSource });
}

function showKey(key) {
  const ref = refFromKey(key);
  if (ref) showPanel({ kind: 'ref', key: refKey(ref) });
}

// --- Trees ---------------------------------------------------------------

class Item extends vscode.TreeItem {
  constructor(label, opts) {
    super(label, opts.children ? vscode.TreeItemCollapsibleState[opts.expanded ? 'Expanded' : 'Collapsed'] : vscode.TreeItemCollapsibleState.None);
    Object.assign(this, opts.props || {});
    this.childrenFn = opts.children;
  }
}

const ICON = {
  Product: 'package', Feature: 'star-empty', Capability: 'zap', CapabilityConcept: 'symbol-namespace', Service: 'server-process',
  Module: 'folder', Owner: 'person', Ownership: 'shield', Release: 'tag', Change: 'git-commit', Incident: 'flame',
  Signal: 'pulse', Topic: 'broadcast', IntegrationEvent: 'broadcast', class: 'symbol-class', slot: 'symbol-field', question: 'question',
};
const ICON_COLOR = {
  Product: 'charts.blue', Feature: 'charts.blue', Capability: 'charts.blue', CapabilityConcept: 'charts.blue',
  Service: 'charts.orange', Module: 'charts.orange', Topic: 'charts.orange', IntegrationEvent: 'charts.orange',
  Owner: 'charts.green', Ownership: 'charts.green', Release: 'charts.purple', Change: 'charts.purple',
  Incident: 'charts.red', Signal: 'charts.red',
};
const iconFor = (t) => new vscode.ThemeIcon(ICON[t] || 'circle-outline', ICON_COLOR[t] ? new vscode.ThemeColor(ICON_COLOR[t]) : undefined);

function nodeItem(n, extra) {
  const groups = () => idx.card({ kind: 'node', id: n.id, item: n }).groups.map((g) =>
    new Item(g.rel, {
      props: { description: String(g.total), iconPath: new vscode.ThemeIcon(g.dir === 'out' ? 'arrow-right' : 'arrow-left') },
      children: () => g.items.slice(0, 200).map((i) => nodeItem(idx.byId.get(i.id))),
    }));
  return new Item(n.l, {
    children: groups,
    props: {
      description: (extra ? extra + ' · ' : '') + n.t,
      tooltip: hoverMarkdown({ kind: 'node', id: n.id, item: n }),
      iconPath: iconFor(n.t),
      command: { command: 'productGraph.show', title: 'Show', arguments: [n.id] },
      contextValue: 'node',
    },
  });
}

class FileTree {
  constructor() { this.changed = new vscode.EventEmitter(); this.onDidChangeTreeData = this.changed.event; }
  refresh() { this.changed.fire(); }
  getTreeItem(e) { return e; }
  getChildren(e) {
    if (e) return e.childrenFn ? e.childrenFn() : [];
    if (!idx) return [new Item('No terms.json found. Run python pg/term_index.py.', { props: { iconPath: new vscode.ThemeIcon('info') } })];
    const ed = vscode.window.activeTextEditor;
    const ctx = ed && fileContext(ed.document.uri);
    if (!ctx) {
      const hits = ed ? collectTerms(ed.document) : [];
      if (!hits.length) return [new Item('This file is not mapped to a product.', { props: { iconPath: new vscode.ThemeIcon('info') } })];
      return [new Item('Terms in this file', { expanded: true, props: { description: String(hits.length) }, children: () => hits.map((r) => r.kind === 'node' ? nodeItem(r.item) : new Item(r.id, { props: { description: r.kind, iconPath: iconFor(r.kind), command: { command: 'productGraph.show', title: 'Show', arguments: [refKey(r)] } } })) })];
    }
    const m = idx.mapFile(ctx.rel, ctx.project);
    if (!m) return [new Item(`Not in a module of ${idx.projects[ctx.project].title}.`, { props: { iconPath: new vscode.ThemeIcon('info') } })];
    const section = (label, nodes, extra) => nodes.length ? [new Item(label, { expanded: true, props: { description: String(nodes.length) }, children: () => nodes.map((n) => nodeItem(n, extra && extra(n))) })] : [];
    return [
      ...section('Features', m.features),
      ...section('Capabilities', m.capabilities, (c) => (c.entry ? 'entry' : '')),
      ...section('Services', m.services),
      ...(m.module ? section('Module', [m.module]) : []),
      ...section('Owners', m.owners),
      ...section('Depends on', m.dependsOn),
      ...section('Needed by', m.neededBy),
      ...section('Incidents', m.incidents),
      ...(m.evidence && m.evidence.length ? [new Item('Evidence in this file', { expanded: true, props: { description: String(m.evidence.length) }, children: () => m.evidence.map((e) => new Item(e.node.l, { props: { description: `line ${e.line} · ${e.node.t}`, iconPath: iconFor(e.node.t), command: { command: 'revealLine', title: 'Reveal', arguments: [{ lineNumber: e.line - 1, at: 'center' }] } } })) })] : []),
      ...section('Recent changes', m.changes.slice(0, 15)),
    ];
  }
}

function collectTerms(doc) {
  const seen = new Map();
  const opts = matchOptions(doc);
  for (let i = 0; i < Math.min(doc.lineCount, 5000); i++) {
    for (const h of idx.findTerms(doc.lineAt(i).text, opts)) if (!seen.has(refKey(h.ref))) seen.set(refKey(h.ref), h.ref);
  }
  return [...seen.values()];
}

class BrowseTree {
  constructor() { this.changed = new vscode.EventEmitter(); this.onDidChangeTreeData = this.changed.event; }
  refresh() { this.changed.fire(); }
  getTreeItem(e) { return e; }
  getChildren(e) {
    if (e) return e.childrenFn ? e.childrenFn() : [];
    if (!idx) return [];
    const order = ['Product', 'Feature', 'Capability', 'CapabilityConcept', 'Service', 'Module', 'Topic', 'IntegrationEvent', 'Owner', 'Incident', 'Signal', 'Release', 'Change', 'Ownership'];
    const byType = {};
    for (const n of idx.data.nodes) (byType[n.t] = byType[n.t] || []).push(n);
    const projects = Object.entries(idx.projects);
    const ontology = new Item('Ontology', {
      props: { iconPath: iconFor('class'), description: `${Object.keys(idx.data.classes).length} classes` },
      children: () => Object.entries(idx.data.classes).map(([k, c]) => new Item(k, {
        props: { description: `${c.count || 0}${c.project ? ' · ' + c.project : ''}`, iconPath: iconFor('class'), tooltip: hoverMarkdown({ kind: 'class', id: k, item: c }), command: { command: 'productGraph.show', title: 'Show', arguments: ['class:' + k] } },
      })),
    });
    const questions = new Item('Questions', {
      props: { iconPath: iconFor('question'), description: String(idx.data.questions.length) },
      children: () => idx.data.questions.map((q) => new Item(`${q.id} ${q.title}`, { props: { iconPath: iconFor('question'), command: { command: 'productGraph.show', title: 'Show', arguments: ['question:' + q.id] } } })),
    });
    const typeItems = order.filter((t) => byType[t]).map((t) => new Item(t, {
      props: { description: String(byType[t].length), iconPath: iconFor(t) },
      children: () => {
        if (projects.length < 2) return byType[t].map((n) => nodeItem(n));
        const shared = byType[t].filter((n) => (n.g || []).length > 1);
        return [
          ...shared.map((n) => nodeItem(n)),
          ...projects.map(([p, info]) => {
            const ns = byType[t].filter((n) => (n.g || []).length === 1 && n.g[0] === p);
            return ns.length ? new Item(info.title, { props: { description: String(ns.length), iconPath: new vscode.ThemeIcon('repo') }, children: () => ns.map((n) => nodeItem(n)) }) : null;
          }).filter(Boolean),
        ];
      },
    }));
    return [ontology, ...typeItems, questions];
  }
}

// --- Activation ------------------------------------------------------------

function activate(context) {
  output = vscode.window.createOutputChannel('Product Graph');
  const sub = (d) => context.subscriptions.push(d);
  const selector = [{ scheme: 'file' }, { scheme: 'untitled' }];

  sub(vscode.languages.registerHoverProvider(selector, {
    provideHover(doc, pos) {
      const hit = termAt(doc, pos);
      if (!hit) return null;
      return new vscode.Hover(hoverMarkdown(hit.ref), new vscode.Range(pos.line, hit.start, pos.line, hit.end));
    },
  }));
  sub(vscode.languages.registerDefinitionProvider(selector, {
    provideDefinition(doc, pos) {
      const hit = termAt(doc, pos);
      return hit ? sourceLocation(hit.ref) : null;
    },
  }));
  // References: every other place in the graph sources that names the same node.
  sub(vscode.languages.registerReferenceProvider(selector, {
    async provideReferences(doc, pos) {
      const hit = termAt(doc, pos);
      if (!hit || !root) return [];
      const files = await vscode.workspace.findFiles(new vscode.RelativePattern(root, '{projects/*/*.yaml,ontology/**/*.yaml,cq/*.rq,*.md}'));
      const locs = [];
      for (const f of files) {
        const lines = fs.readFileSync(f.fsPath, 'utf8').split('\n');
        lines.forEach((line, i) => {
          for (const h of idx.findTerms(line, { slotKeys: f.fsPath.endsWith('.yaml'), classes: true })) {
            if (refKey(h.ref) === refKey(hit.ref)) locs.push(new vscode.Location(f, new vscode.Range(i, h.start, i, h.end)));
          }
        });
      }
      return locs;
    },
  }));

  // Underlines.
  const deco = vscode.window.createTextEditorDecorationType({ textDecoration: 'underline dotted', cursor: 'pointer' });
  sub(deco);
  const decorate = (ed) => {
    if (!ed) return;
    if (!idx || !vscode.workspace.getConfiguration('productGraph').get('underline')) return ed.setDecorations(deco, []);
    const ranges = [];
    const opts = matchOptions(ed.document);
    for (const vr of ed.visibleRanges) {
      for (let i = Math.max(0, vr.start.line - 50); i <= Math.min(ed.document.lineCount - 1, vr.end.line + 50); i++) {
        for (const h of idx.findTerms(ed.document.lineAt(i).text, opts)) ranges.push(new vscode.Range(i, h.start, i, h.end));
      }
    }
    ed.setDecorations(deco, ranges);
  };
  let timer = null;
  const decorateSoon = (ed) => { clearTimeout(timer); timer = setTimeout(() => decorate(ed), 120); };

  // Where the open file sits: status bar and a lens above line 1.
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  status.command = 'productGraph.showFile';
  sub(status);
  const updateStatus = () => {
    const ed = vscode.window.activeTextEditor;
    const ctx = ed && fileContext(ed.document.uri);
    const m = ctx && idx.mapFile(ctx.rel, ctx.project);
    if (!m || !m.services.length) { status.hide(); return; }
    const cap = m.capabilities.find((c) => c.entry) || m.capabilities[0];
    status.text = `$(type-hierarchy) ${m.services.map((s) => s.l).join(', ')}${cap ? ' · ' + cap.l : ''}`;
    const md = new vscode.MarkdownString(`**${esc(idx.projects[m.project].title)}**\n\n`, true);
    md.supportHtml = true;
    if (m.features.length) md.appendMarkdown(`Features: ${m.features.map((f) => f.l).join(', ')}\n\n`);
    if (m.capabilities.length) md.appendMarkdown(`Capabilities: ${m.capabilities.map((c) => c.l + (c.entry ? ' (entry)' : '')).join(', ')}\n\n`);
    if (m.owners.length) md.appendMarkdown(`Owners: ${m.owners.map((o) => o.l).join(', ')}`);
    status.tooltip = md;
    status.show();
  };

  sub(vscode.languages.registerCodeLensProvider(selector, {
    onDidChangeCodeLenses: onIndex,
    provideCodeLenses(doc) {
      if (!idx || !vscode.workspace.getConfiguration('productGraph').get('codeLens')) return [];
      const ctx = fileContext(doc.uri);
      const m = ctx && idx.mapFile(ctx.rel, ctx.project);
      if (!m) return [];
      const top = new vscode.Range(0, 0, 0, 0);
      const lens = (title, args, tooltip) => new vscode.CodeLens(top, { title, command: 'productGraph.show', arguments: [args], tooltip });
      const lenses = [];
      lenses.push(new vscode.CodeLens(top, { title: '$(type-hierarchy) Product graph', command: 'productGraph.showFile', tooltip: 'Show where this file sits in the product' }));
      for (const f of m.features.slice(0, 3)) lenses.push(lens(`$(star-empty) ${f.l}`, f.id, 'Feature'));
      for (const c of m.capabilities.slice(0, 3)) lenses.push(lens(`$(zap) ${c.l}${c.entry ? ' ★' : ''}`, c.id, c.entry ? 'Capability · this service is its entry point' : 'Capability'));
      for (const s of m.services) lenses.push(lens(`$(server-process) ${s.l}`, s.id, 'Service'));
      for (const o of m.owners.slice(0, 2)) lenses.push(lens(`$(person) ${o.l}`, o.id, 'Owner'));
      if (m.incidents.length) lenses.push(lens(`$(flame) ${m.incidents.length} incident${m.incidents.length > 1 ? 's' : ''}`, m.incidents[0].id, 'Incidents that hit this service'));
      for (const e of (m.evidence || []).slice(0, 50)) {
        const r = new vscode.Range(e.line - 1, 0, e.line - 1, 0);
        lenses.push(new vscode.CodeLens(r, { title: `$(link) evidence for ${e.node.t} ${e.node.l}`, command: 'productGraph.show', arguments: [e.node.id] }));
      }
      return lenses;
    },
  }));

  const fileTree = new FileTree();
  const browseTree = new BrowseTree();
  sub(vscode.window.registerTreeDataProvider('productGraph.file', fileTree));
  sub(vscode.window.registerTreeDataProvider('productGraph.browse', browseTree));

  sub(vscode.commands.registerCommand('productGraph.show', (key) => showKey(key)));
  sub(vscode.commands.registerCommand('productGraph.openSource', (key) => openSource(key)));
  sub(vscode.commands.registerCommand('productGraph.reload', () => load()));
  sub(vscode.commands.registerCommand('productGraph.showFile', () => {
    const ed = vscode.window.activeTextEditor;
    if (!ed || !idx) return;
    const ctx = fileContext(ed.document.uri);
    if (!ctx) {
      const hit = termAt(ed.document, ed.selection.active);
      if (hit) return showKey(refKey(hit.ref));
      return vscode.window.showInformationMessage('This file is not part of a product in the graph. Set productGraph.repositories to map its folder.');
    }
    showPanel({ kind: 'file', rel: ctx.rel, project: ctx.project });
  }));
  sub(vscode.commands.registerCommand('productGraph.find', async () => {
    if (!idx) return vscode.window.showWarningMessage('No terms.json found. Run python pg/term_index.py in product-graph/.');
    const qp = vscode.window.createQuickPick();
    qp.placeholder = 'Find a feature, capability, service, class… (type to search)';
    qp.matchOnDescription = true;
    const toItems = (rs) => rs.map((r) => ({
      label: `$(${ICON[r.type] || ICON[r.kind] || 'circle-outline'}) ${r.label}`,
      description: r.type + (r.kind === 'node' ? ' · ' + (r.item.g || []).map((g) => (idx.projects[g] || {}).title || g).join(', ') : ''),
      detail: r.kind === 'node' ? r.id : (r.item.d || '').slice(0, 120),
      key: refKey(r),
    }));
    qp.items = toItems(idx.search('', 40));
    qp.onDidChangeValue((v) => { qp.items = toItems(idx.search(v, 60)); });
    qp.onDidAccept(() => { const it = qp.selectedItems[0]; qp.hide(); if (it) showKey(it.key); });
    qp.show();
  }));
  sub(vscode.commands.registerCommand('productGraph.openExplorer', () => {
    if (!root) return;
    const page = path.join(root, 'viz', 'index.html');
    if (fs.existsSync(page)) vscode.env.openExternal(vscode.Uri.file(page));
    else vscode.window.showInformationMessage('viz/index.html not found next to terms.json.');
  }));

  const refreshAll = () => {
    fileTree.refresh(); browseTree.refresh(); updateStatus();
    for (const ed of vscode.window.visibleTextEditors) decorate(ed);
  };
  sub(onIndex(refreshAll));
  sub(vscode.window.onDidChangeActiveTextEditor(() => { fileTree.refresh(); updateStatus(); }));
  sub(vscode.window.onDidChangeTextEditorVisibleRanges((e) => decorateSoon(e.textEditor)));
  sub(vscode.workspace.onDidChangeTextDocument((e) => { const ed = vscode.window.activeTextEditor; if (ed && ed.document === e.document) decorateSoon(ed); }));
  sub(vscode.window.onDidChangeVisibleTextEditors((eds) => eds.forEach(decorate)));
  sub(vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration('productGraph')) { projectCache.clear(); if (e.affectsConfiguration('productGraph.termsFile')) load(); else refreshAll(); } }));
  sub(vscode.window.onDidChangeActiveColorTheme(() => { if (panel && history.length) render(history[history.length - 1]); }));

  // Rebuilding the graph rewrites terms.json; pick it up.
  const watcher = vscode.workspace.createFileSystemWatcher('**/{ext/terms.json,map/files.json}');
  watcher.onDidChange(() => load());
  watcher.onDidCreate(() => load());
  sub(watcher);

  load();
  return { get index() { return idx; }, fileContext, hoverMarkdown, load };
}

function deactivate() {}

module.exports = { activate, deactivate };
