/* Product graph core: one index over ext/terms.json, shared by the VS Code and
 * browser extensions. No dependencies, no DOM; works as a CommonJS module and
 * as a classic script (window.ProductGraph).
 *
 *   const pg = ProductGraph.createIndex(termsJson);
 *   pg.findTerms(line)          -> [{start, end, text, ref}]   what to underline
 *   pg.resolve(text)            -> ref | null                  one term
 *   pg.card(ref)                -> {title, type, color, chain, facts, groups}
 *   pg.mapFile(path, project)   -> where a file sits in the product
 *   pg.search(query)            -> ranked refs
 *   pg.neighbourhoodSvg(ref)    -> SVG string: in-links | node | out-links
 *
 * A ref is {kind: 'node'|'class'|'slot'|'question'|'enum', id, item}.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.ProductGraph = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // Same palette as the explorer (viz/index.html): one colour per layer of the ontology.
  const LAYER = { intent: '#257de0', code: '#f47230', ownership: '#00a383', change: '#6a4ce2', signals: '#ec4647' };
  const TYPE_COLOR = {
    Product: LAYER.intent, Feature: LAYER.intent, Capability: LAYER.intent, CapabilityConcept: LAYER.intent,
    Service: LAYER.code, Module: LAYER.code, Dependency: LAYER.code, Topic: LAYER.code, IntegrationEvent: LAYER.code,
    Owner: LAYER.ownership, Ownership: LAYER.ownership, Release: LAYER.change, Change: LAYER.change,
    Incident: LAYER.signals, Signal: LAYER.signals,
  };
  const KIND_COLOR = { class: '#5a6072', slot: '#5a6072', question: '#5a6072', enum: '#5a6072' };

  // An edge read backwards, from its target: "Capability implemented by Service"
  // reads "Service implements Capability".
  const INVERSE = {
    'implemented by': 'implements', 'built from': 'builds', delivers: 'delivered by',
    'has feature': 'feature of', 'has capability': 'capability of', 'entry service': 'entry for',
    'depends on': 'needed by', touches: 'changed by', 'in release': 'contains',
    'tagged to': 'signals', 'part of incident': 'signals', concept: 'instances',
    'owned by': 'owns', affects: 'hit by', 'published by': 'publishes',
    'subscribed by': 'subscribes to', 'consumed by': 'consumes', follows: 'followed by',
  };
  // Which way a reader walks first, by type: towards the product, then the code.
  const GROUP_ORDER = [
    'feature of', 'delivered by', 'delivers', 'capability of', 'instances', 'concept',
    'entry for', 'implements', 'entry service', 'implemented by', 'built from', 'builds',
    'depends on', 'needed by', 'publishes', 'published by', 'subscribes to', 'subscribed by',
    'consumes', 'consumed by', 'owns', 'owned by', 'hit by', 'affects', 'signals', 'tagged to',
    'part of incident', 'changed by', 'touches', 'in release', 'contains', 'follows', 'followed by',
  ];
  const HUMAN_TYPES = new Set(['Product', 'Feature', 'Capability', 'CapabilityConcept']);

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
  const reEsc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  function createIndex(data) {
    const byId = new Map();
    const out = new Map();
    const inn = new Map();
    for (const n of data.nodes) byId.set(n.id, n);
    for (const [s, p, t] of data.edges) {
      if (!out.has(s)) out.set(s, []);
      if (!inn.has(t)) inn.set(t, []);
      out.get(s).push([p, t]);
      inn.get(t).push([p, s]);
    }
    const classes = data.classes || {};
    const slots = data.slots || {};
    const enums = data.enums || {};
    const questions = new Map((data.questions || []).map((q) => [q.id, q]));
    const aliases = data.aliases || {};
    const namespaces = data.namespaces || {};
    const enumOf = new Map();
    for (const [e, vals] of Object.entries(enums)) for (const v of Object.keys(vals)) if (!enumOf.has(v)) enumOf.set(v, e);

    const outs = (id, p) => (out.get(id) || []).filter((e) => !p || e[0] === p).map((e) => byId.get(e[1])).filter(Boolean);
    const ins = (id, p) => (inn.get(id) || []).filter((e) => !p || e[0] === p).map((e) => byId.get(e[1])).filter(Boolean);

    // --- Matching ---------------------------------------------------------
    const prefixAlt = Object.keys(aliases).sort((a, b) => b.length - a.length).map(reEsc).join('|');
    const nsAlt = Object.keys(namespaces).sort((a, b) => b.length - a.length).map(reEsc).join('|');
    const classAlt = Object.keys(classes).sort((a, b) => b.length - a.length).map(reEsc).join('|');
    const slotAlt = Object.keys(slots).sort((a, b) => b.length - a.length).map(reEsc).join('|');
    // prefix:local (otel:service/cart, pg:Capability), a full IRI, or CQ-01.
    const termRe = new RegExp(
      [
        nsAlt ? `(?:${nsAlt})[\\w./-]*[\\w/]` : null,
        prefixAlt ? `(?<![\\w-])(?:${prefixAlt}):[A-Za-z][\\w./-]*[\\w]` : null,
        '\\bCQ-\\d{2}\\b',
        // A project ontology class IRI (…/ontology/Topic) is caught by the namespace rule.
      ].filter(Boolean).join('|'),
      'g',
    );
    const bareClassRe = classAlt ? new RegExp(`\\b(?:${classAlt})\\b`, 'g') : null;
    const slotKeyRe = slotAlt ? new RegExp(`^(\\s*(?:-\\s+)?)(${slotAlt})(?=\\s*:)`) : null;
    const labelIndex = new Map();
    for (const n of data.nodes) {
      if (!HUMAN_TYPES.has(n.t) && !(n.t === 'Service' && /-/.test(n.l)) && n.t !== 'IntegrationEvent' && n.t !== 'Topic') continue;
      if (n.l.length < 4) continue;
      // Exact case, plus sentence case inside prose for names of two words or more
      // ("Place order" and "place order"), never a lone lower-case word ("checkout").
      const forms = new Set([n.l]);
      if (/\s/.test(n.l)) forms.add(n.l[0].toLowerCase() + n.l.slice(1));
      for (const f of forms) {
        if (!labelIndex.has(f)) labelIndex.set(f, []);
        labelIndex.get(f).push(n);
      }
    }
    const LABEL_RANK = { Feature: 0, Capability: 1, Product: 2, Service: 3, Topic: 4, IntegrationEvent: 4, CapabilityConcept: 5 };
    for (const list of labelIndex.values()) list.sort((a, b) => (LABEL_RANK[a.t] ?? 9) - (LABEL_RANK[b.t] ?? 9));
    const labelAlt = [...labelIndex.keys()].sort((a, b) => b.length - a.length).map(reEsc).join('|');
    const labelRe = labelAlt ? new RegExp(`(?<![\\w-])(?:${labelAlt})(?![\\w-])`, 'g') : null;
    // Slots every node carries say nothing about the product; don't underline them as keys.
    const QUIET_SLOTS = new Set(['id', 'label', 'origin', 'evidence']);

    function canonical(text) {
      text = text.replace(/[.,;:)\]}>'"]+$/, '');
      for (const [ns, p] of Object.entries(namespaces)) {
        if (text.startsWith(ns)) {
          const rest = text.slice(ns.length);
          if (rest.startsWith('ontology/')) return 'class:' + rest.slice('ontology/'.length);
          return p + ':' + rest;
        }
      }
      if (text.startsWith('https://onto.example/ontology/product/')) return 'class:' + text.split('/').pop();
      const i = text.indexOf(':');
      if (i < 0) return text;
      const p = aliases[text.slice(0, i)];
      return p ? p + ':' + text.slice(i + 1) : text;
    }

    /** One term to a ref. opts.project prefers that project's node when a name is shared. */
    function resolve(text, opts) {
      if (!text) return null;
      const project = opts && opts.project;
      if (/^CQ-\d{2}$/.test(text) && questions.has(text)) return { kind: 'question', id: text, item: questions.get(text) };
      const c = canonical(text);
      if (c.startsWith('class:')) {
        const name = c.slice(6);
        if (classes[name]) return { kind: 'class', id: name, item: classes[name] };
        if (slots[name]) return { kind: 'slot', id: name, item: slots[name] };
        if (enums[name]) return { kind: 'enum', id: name, item: enums[name] };
        return null;
      }
      if (byId.has(c)) return { kind: 'node', id: c, item: byId.get(c) };
      if (classes[text]) return { kind: 'class', id: text, item: classes[text] };
      if (slots[text]) return { kind: 'slot', id: text, item: slots[text] };
      if (enums[text]) return { kind: 'enum', id: text, item: enums[text] };
      const lab = labelIndex.get(text);
      if (lab) {
        const n = (project && lab.find((x) => (x.g || []).length === 1 && x.g[0] === project)) || lab[0];
        return { kind: 'node', id: n.id, item: n };
      }
      return null;
    }

    /** Terms in one line of text. opts: {classes, slotKeys, labels} turn on the looser matchers. */
    function findTerms(line, opts) {
      opts = opts || {};
      const hits = [];
      const taken = (s, e) => hits.some((h) => s < h.end && e > h.start);
      const add = (start, text, ref) => {
        const end = start + text.length;
        if (ref && !taken(start, end)) hits.push({ start, end, text, ref });
      };
      termRe.lastIndex = 0;
      let m;
      while ((m = termRe.exec(line))) {
        const text = m[0].replace(/[.,;:)\]}>'"]+$/, '');
        add(m.index, text, resolve(text));
      }
      if (opts.slotKeys && slotKeyRe) {
        const k = slotKeyRe.exec(line);
        if (k && !QUIET_SLOTS.has(k[2])) add(k[1].length, k[2], resolve(k[2]));
      }
      if (opts.classes && bareClassRe) {
        bareClassRe.lastIndex = 0;
        while ((m = bareClassRe.exec(line))) add(m.index, m[0], resolve(m[0]));
      }
      if (opts.labels && labelRe) {
        labelRe.lastIndex = 0;
        while ((m = labelRe.exec(line))) add(m.index, m[0], resolve(m[0], opts));
      }
      return hits.sort((a, b) => a.start - b.start);
    }

    // --- Cards ------------------------------------------------------------
    function groupsOf(id) {
      const g = new Map();
      for (const [p, t] of out.get(id) || []) {
        const n = byId.get(t);
        if (!n) continue;
        if (!g.has(p)) g.set(p, { rel: p, dir: 'out', items: [] });
        g.get(p).items.push(n);
      }
      for (const [p, s] of inn.get(id) || []) {
        const n = byId.get(s);
        if (!n) continue;
        const rel = INVERSE[p] || p + ' (from)';
        if (!g.has(rel)) g.set(rel, { rel, dir: 'in', items: [] });
        g.get(rel).items.push(n);
      }
      const rank = (r) => { const i = GROUP_ORDER.indexOf(r); return i < 0 ? 99 : i; };
      return [...g.values()].sort((a, b) => rank(a.rel) - rank(b.rel));
    }

    /** A short chain from the product down to the code, for the top of a card. */
    function chainOf(n) {
      const pick = (arr) => arr[0];
      const steps = [];
      const push = (x) => { if (x && !steps.some((s) => s.id === x.id)) steps.push(x); };
      if (n.t === 'Service') {
        const caps = ins(n.id, 'implemented by');
        const cap = ins(n.id, 'entry service')[0] || pick(caps);
        const feat = cap && pick(ins(cap.id, 'delivers'));
        push(feat); push(cap); push(n); push(pick(outs(n.id, 'built from')));
      } else if (n.t === 'Module') {
        const svc = pick(ins(n.id, 'built from'));
        const cap = svc && (ins(svc.id, 'entry service')[0] || pick(ins(svc.id, 'implemented by')));
        push(cap && pick(ins(cap.id, 'delivers'))); push(cap); push(svc); push(n);
      } else if (n.t === 'Capability') {
        push(pick(ins(n.id, 'delivers'))); push(n); push(pick(outs(n.id, 'entry service')));
      } else if (n.t === 'Feature') {
        push(pick(ins(n.id, 'has feature'))); push(n); push(pick(outs(n.id, 'delivers')));
      } else if (n.t === 'Change') {
        push(pick(outs(n.id, 'in release'))); push(n); push(pick(outs(n.id, 'touches')));
      } else if (n.t === 'Signal') {
        push(pick(outs(n.id, 'part of incident'))); push(n); push(pick(outs(n.id, 'tagged to')));
      }
      return steps.length > 1 ? steps : [];
    }

    function nodeFacts(n) {
      const a = n.a || {};
      const f = [];
      const projects = (n.g || []).map((g) => (data.projects[g] || {}).title || g).join(', ');
      if (projects) f.push(['project', projects]);
      for (const k of ['service_kind', 'language', 'path', 'path_pattern', 'tag', 'released_on', 'change_kind', 'pull_request', 'signal_kind', 'count', 'out_of', 'confidence', 'triggered_by_flag', 'started_at', 'owner_kind', 'precedence']) {
        if (a[k] !== undefined && a[k] !== null && a[k] !== '') f.push([k.replace(/_/g, ' '), Array.isArray(a[k]) ? a[k].join(', ') : String(a[k])]);
      }
      if (a.reads_flag) f.push(['reads flag', [].concat(a.reads_flag).join(', ')]);
      if (a.origin) f.push(['origin', a.origin]);
      return f;
    }

    function card(ref) {
      if (!ref) return null;
      if (ref.kind === 'node') {
        const n = ref.item;
        return {
          kind: 'node', id: n.id, title: n.l, type: n.t, color: TYPE_COLOR[n.t] || '#5a6072',
          description: (classes[n.t] || {}).d || '',
          chain: chainOf(n).map((s) => ({ id: s.id, l: s.l, t: s.t, color: TYPE_COLOR[s.t], self: s.id === n.id })),
          facts: nodeFacts(n),
          groups: groupsOf(n.id).map((g) => ({ rel: g.rel, dir: g.dir, total: g.items.length, items: g.items.map((x) => ({ id: x.id, l: x.l, t: x.t, color: TYPE_COLOR[x.t] })) })),
          evidence: [].concat((n.a || {}).evidence || []),
          src: n.src || null,
        };
      }
      if (ref.kind === 'class') {
        const c = ref.item;
        const chainUp = [];
        let cur = ref.id;
        while (cur && classes[cur] && chainUp.length < 6) { chainUp.unshift(cur); cur = classes[cur].is_a; }
        const examples = data.nodes.filter((n) => n.t === ref.id).slice(0, 8);
        const sub = Object.entries(classes).filter(([, v]) => v.is_a === ref.id).map(([k]) => k);
        return {
          kind: 'class', id: ref.id, title: ref.id, type: c.abstract ? 'abstract class' : 'class', color: TYPE_COLOR[ref.id] || KIND_COLOR.class,
          description: c.d,
          chain: chainUp.map((k) => ({ id: 'class:' + k, l: k, t: 'class', color: TYPE_COLOR[k] || KIND_COLOR.class, self: k === ref.id })),
          facts: [
            ['defined in', c.project ? `${c.project} ontology` : 'core ontology'],
            ['instances', String(c.count || 0)],
            ...(c.aliases && c.aliases.length ? [['also called', c.aliases.join(', ')]] : []),
          ],
          slots: (c.slots || []).map((s) => ({ name: s, range: (slots[s] || {}).range || '', required: (c.required || []).includes(s), many: !!(slots[s] || {}).many })),
          groups: [
            ...(sub.length ? [{ rel: 'subclasses', dir: 'in', total: sub.length, items: sub.map((k) => ({ id: 'class:' + k, l: k, t: 'class', color: TYPE_COLOR[k] || KIND_COLOR.class })) }] : []),
            ...(examples.length ? [{ rel: 'instances', dir: 'in', total: c.count, items: examples.map((x) => ({ id: x.id, l: x.l, t: x.t, color: TYPE_COLOR[x.t] })) }] : []),
          ],
          src: c.src,
        };
      }
      if (ref.kind === 'slot') {
        const s = ref.item;
        const owners = Object.entries(classes).filter(([, c]) => (c.slots || []).includes(ref.id)).map(([k]) => k);
        const range = s.range;
        return {
          kind: 'slot', id: ref.id, title: ref.id, type: 'slot', color: KIND_COLOR.slot,
          description: s.d,
          chain: owners.length && range ? [
            { id: 'class:' + owners[0], l: owners.join(' / '), t: 'class', color: TYPE_COLOR[owners[0]] || KIND_COLOR.class },
            { id: 'slot:' + ref.id, l: ref.id + (s.many ? ' *' : ''), t: 'slot', color: KIND_COLOR.slot, self: true },
            { id: (classes[range] ? 'class:' : 'enum:') + range, l: range, t: classes[range] ? 'class' : 'value', color: TYPE_COLOR[range] || KIND_COLOR.enum },
          ] : [],
          facts: [['range', range || 'string'], ['many values', s.many ? 'yes' : 'no'], ['defined in', s.project ? `${s.project} ontology` : 'core ontology']],
          values: enums[range] ? Object.entries(enums[range]).map(([k, d]) => ({ name: k, d })) : null,
          groups: [],
          src: s.src,
        };
      }
      if (ref.kind === 'enum') {
        return {
          kind: 'enum', id: ref.id, title: ref.id, type: 'value set', color: KIND_COLOR.enum, description: '', chain: [], facts: [],
          values: Object.entries(ref.item).map(([k, d]) => ({ name: k, d })), groups: [], src: null,
        };
      }
      if (ref.kind === 'question') {
        const q = ref.item;
        return {
          kind: 'question', id: q.id, title: q.title, type: 'competency question', color: KIND_COLOR.question,
          description: '', chain: [],
          facts: Object.entries(q.params || {}).map(([k, v]) => ['binds ' + k, v]),
          groups: [], src: q.src || null,
        };
      }
      return null;
    }

    // --- Where a file sits ------------------------------------------------
    function ownersFor(path, project) {
      const rules = data.nodes.filter((n) => n.t === 'Ownership' && (!project || (n.g || []).includes(project)));
      const match = rules.filter((r) => {
        const p = String((r.a || {}).path_pattern || '');
        return p === '*' || path.startsWith(p.replace(/\*\*$/, '').replace(/^\//, ''));
      });
      if (!match.length) return { owners: [], rule: null };
      const top = Math.max(...match.map((r) => Number((r.a || {}).precedence || 0)));
      const win = match.filter((r) => Number((r.a || {}).precedence || 0) === top);
      return { owners: [...new Set(win.flatMap((r) => outs(r.id, 'owned by')))], rule: win[0] };
    }

    // Per-file repo maps (projects/<name>/map/files.json, from pg/repomap.py), when present.
    const repoMaps = {};
    function attachRepoMap(project, map) { if (map && map.files) repoMaps[project] = map; }

    /** Where a repository path sits: module, services, capabilities, features, owners, changes, signals. */
    function mapFile(path, project) {
      path = path.replace(/\\/g, '/').replace(/^\.?\//, '');
      const base = mapFileFromGraph(path, project);
      const rm = project && repoMaps[project] && repoMaps[project].files[path];
      if (!rm) return base;
      const node = (key) => byId.get(project + ':' + key);
      const evidence = (rm.evidence_for || []).map((e) => ({ line: e.line, node: node(e.node), label: e.label })).filter((e) => e.node);
      const definitions = rm.definitions || [];
      return Object.assign(base || { path, project, module: node(rm.anchor) || null, services: (rm.services || []).map(node).filter(Boolean), capabilities: [], features: [], owners: [], ownerRule: null, changes: [], signals: [], incidents: [], dependsOn: [], neededBy: [] }, { evidence, definitions, lines: rm.lines || null });
    }

    function mapFileFromGraph(path, project) {
      const inProject = (n) => !project || (n.g || []).includes(project);
      let module = null;
      for (const n of data.nodes) {
        if (n.t !== 'Module' || !inProject(n)) continue;
        const p = String((n.a || {}).path || '');
        if (p && (path === p || path.startsWith(p + '/')) && (!module || p.length > module.a.path.length)) module = n;
      }
      let services = module ? ins(module.id, 'built from') : [];
      if (!services.length) {
        services = data.nodes.filter((n) => n.t === 'Service' && inProject(n) && (n.a || {}).path && (path === n.a.path || path.startsWith(n.a.path + '/')));
      }
      if (!module && !services.length) return null;
      const caps = [];
      for (const s of services) for (const c of ins(s.id, 'implemented by')) if (!caps.some((x) => x.cap.id === c.id)) caps.push({ cap: c, entry: outs(c.id, 'entry service').some((e) => e.id === s.id) });
      caps.sort((a, b) => b.entry - a.entry);
      const features = [];
      for (const { cap } of caps) for (const f of ins(cap.id, 'delivers')) if (!features.some((x) => x.id === f.id)) features.push(f);
      const { owners, rule } = ownersFor(path, project || (module || services[0]).g[0]);
      const changes = module ? ins(module.id, 'touches') : [];
      const signals = services.flatMap((s) => ins(s.id, 'tagged to'));
      const incidents = [...new Set(services.flatMap((s) => ins(s.id, 'affects')))];
      const deps = services.flatMap((s) => outs(s.id, 'depends on'));
      const dependents = services.flatMap((s) => ins(s.id, 'depends on'));
      return {
        path, project: project || (module || services[0]).g[0], module, services,
        capabilities: caps.map((c) => ({ ...c.cap, entry: c.entry })), features, owners, ownerRule: rule,
        changes, signals, incidents,
        dependsOn: [...new Set(deps)], neededBy: [...new Set(dependents)],
      };
    }

    // --- Search -----------------------------------------------------------
    function search(query, limit) {
      limit = limit || 30;
      const q = String(query || '').trim().toLowerCase();
      const all = [
        ...data.nodes.map((n) => ({ kind: 'node', id: n.id, item: n, label: n.l, type: n.t })),
        ...Object.entries(classes).map(([k, v]) => ({ kind: 'class', id: k, item: v, label: k, type: 'class' })),
        ...Object.entries(slots).map(([k, v]) => ({ kind: 'slot', id: k, item: v, label: k, type: 'slot' })),
        ...[...questions.values()].map((v) => ({ kind: 'question', id: v.id, item: v, label: `${v.id} ${v.title}`, type: 'question' })),
      ];
      const typeRank = { Feature: 0, Capability: 1, Service: 2, Product: 0, class: 3, CapabilityConcept: 3, Module: 4, Owner: 4, Topic: 4, IntegrationEvent: 4, question: 5, slot: 6, Incident: 6, Signal: 7, Release: 7, Ownership: 8, Change: 9 };
      if (!q) return all.filter((r) => typeRank[r.type] <= 2).slice(0, limit);
      const scored = [];
      for (const r of all) {
        const l = r.label.toLowerCase();
        const id = r.id.toLowerCase();
        let s = -1;
        if (l === q || id === q) s = 100;
        else if (l.startsWith(q)) s = 80;
        else if (l.split(/[\s/_-]+/).some((w) => w.startsWith(q))) s = 60;
        else if (l.includes(q) || id.includes(q)) s = 40;
        if (s < 0) continue;
        scored.push([s - (typeRank[r.type] ?? 9) * 2, r]);
      }
      return scored.sort((a, b) => b[0] - a[0] || a[1].label.localeCompare(b[1].label)).slice(0, limit).map((x) => x[1]);
    }

    // --- A picture of one node's neighbourhood ----------------------------
    /** Three columns: what points here | the node | what it points to. Returns an SVG string. */
    function neighbourhoodSvg(ref, opts) {
      opts = opts || {};
      const dark = opts.theme === 'dark';
      const ink = dark ? '#e8ebf5' : '#0b0d14';
      const mute = dark ? '#9aa2b8' : '#5a6072';
      const line = dark ? '#3a4466' : '#c9d2ee';
      const bg = opts.background || (dark ? '#0a0d18' : '#ffffff');
      const c = card(ref);
      if (!c) return '';
      const maxPer = opts.maxPerGroup || 4;
      const maxGroups = opts.maxGroups || 4;
      const W = opts.width || 560;
      const colW = Math.round(W * 0.34);
      const left = c.groups.filter((g) => g.dir === 'in').slice(0, maxGroups);
      const right = c.groups.filter((g) => g.dir === 'out').slice(0, maxGroups);
      const ROW = 20, HEAD = 18, GAP = 8;
      const colHeight = (gs) => gs.reduce((h, g) => h + HEAD + Math.min(g.items.length, maxPer) * ROW + (g.items.length > maxPer ? ROW : 0) + GAP, 0);
      const H = Math.max(64, colHeight(left), colHeight(right)) + 8;
      const cx = W / 2, cy = H / 2;
      const parts = [];
      const font = 'font-family="Inter,Segoe UI,system-ui,sans-serif"';
      parts.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" ${font}>`);
      parts.push(`<rect width="${W}" height="${H}" rx="8" fill="${bg}"/>`);
      const links = [];
      const column = (gs, x0, align) => {
        let y = Math.max(4, cy - colHeight(gs) / 2);
        for (const g of gs) {
          const tx = align === 'start' ? x0 : x0 + colW;
          parts.push(`<text x="${tx}" y="${y + 12}" font-size="10" font-weight="600" letter-spacing=".04em" fill="${mute}" text-anchor="${align}">${esc(g.rel.toUpperCase())}${g.total > 1 ? ' · ' + g.total : ''}</text>`);
          y += HEAD;
          for (const it of g.items.slice(0, maxPer)) {
            const dotX = align === 'start' ? x0 + 5 : x0 + colW - 5;
            const textX = align === 'start' ? x0 + 15 : x0 + colW - 15;
            parts.push(`<g class="pg-item" data-id="${esc(it.id)}" style="cursor:pointer"><circle cx="${dotX}" cy="${y + 8}" r="4.5" fill="${it.color || mute}"/>`);
            parts.push(`<text x="${textX}" y="${y + 12}" font-size="12" fill="${ink}" text-anchor="${align}"><title>${esc(it.t + ' · ' + it.id)}</title>${esc(clip(it.l, Math.floor(colW / 7.2)))}</text></g>`);
            links.push({ x: align === 'start' ? x0 - 2 : x0 + colW + 2, y: y + 8, color: it.color, dir: g.dir });
            y += ROW;
          }
          if (g.items.length > maxPer) {
            parts.push(`<text x="${align === 'start' ? x0 + 15 : x0 + colW - 15}" y="${y + 12}" font-size="11" fill="${mute}" text-anchor="${align}">+${g.total - maxPer} more</text>`);
            y += ROW;
          }
          y += GAP;
        }
      };
      const leftX = 8, rightX = W - colW - 8;
      // Draw links first so nodes sit on top.
      const linkStart = parts.length;
      column(left, leftX, 'end');
      column(right, rightX, 'start');
      const boxW = Math.min(W - 2 * colW - 40, Math.max(90, c.title.length * 7 + 24));
      const bx = cx - boxW / 2;
      const linkSvg = links.map((l) => {
        const ex = l.x < cx ? bx : bx + boxW;
        const mx = (l.x + ex) / 2;
        return `<path d="M${l.x} ${l.y} C${mx} ${l.y} ${mx} ${cy} ${ex} ${cy}" fill="none" stroke="${line}" stroke-width="1.3"/>`;
      });
      parts.splice(linkStart, 0, ...linkSvg);
      const boxH = 46;
      parts.push(`<rect x="${bx}" y="${cy - boxH / 2}" width="${boxW}" height="${boxH}" rx="10" fill="${c.color}"/>`);
      parts.push(`<text x="${cx}" y="${cy - 4}" font-size="13" font-weight="700" fill="#ffffff" text-anchor="middle">${esc(clip(c.title, Math.floor(boxW / 7.4)))}</text>`);
      parts.push(`<text x="${cx}" y="${cy + 13}" font-size="10" fill="#ffffffcc" text-anchor="middle" letter-spacing=".05em">${esc(c.type.toUpperCase())}</text>`);
      if (!left.length && !right.length) {
        parts.push(`<text x="${cx}" y="${H - 6}" font-size="11" fill="${mute}" text-anchor="middle">no links in the graph</text>`);
      }
      parts.push('</svg>');
      return parts.join('');
    }

    const stats = () => {
      const byType = {};
      for (const n of data.nodes) byType[n.t] = (byType[n.t] || 0) + 1;
      return { nodes: data.nodes.length, edges: data.edges.length, classes: Object.keys(classes).length, byType };
    };

    return {
      data, byId, outs, ins, resolve, canonical, findTerms, card, mapFile, attachRepoMap, ownersFor, search,
      neighbourhoodSvg, stats, projects: data.projects || {}, TYPE_COLOR,
    };
  }

  return { createIndex, TYPE_COLOR, KIND_COLOR, esc };
});
