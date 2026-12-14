'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const ext = path.resolve(__dirname, '..');
const { createIndex } = require(path.join(ext, 'core', 'graph-core.js'));
const pg = createIndex(JSON.parse(fs.readFileSync(path.join(ext, 'terms.json'), 'utf8')));
const ids = (hits) => hits.map((h) => (h.ref.kind === 'node' ? h.ref.id : `${h.ref.kind}:${h.ref.id}`));

test('every way a file names a node resolves to the same node', () => {
  for (const t of ['otel:service/cart', 'otel-demo:service/cart', 'https://onto.example/projects/otel-demo/service/cart']) {
    assert.strictEqual(pg.resolve(t).id, 'otel-demo:service/cart', t);
  }
  assert.strictEqual(pg.resolve('pg:Capability').kind, 'class');
  assert.strictEqual(pg.resolve('otelo:Topic').id, 'Topic');
  assert.strictEqual(pg.resolve('CQ-02').kind, 'question');
});

test('findTerms: ids always, classes, slot keys and names only when asked', () => {
  assert.deepStrictEqual(ids(pg.findTerms('  entry_service: otel:service/checkout')), ['otel-demo:service/checkout']);
  assert.deepStrictEqual(ids(pg.findTerms('  entry_service: otel:service/checkout', { slotKeys: true })), ['slot:entry_service', 'otel-demo:service/checkout']);
  assert.deepStrictEqual(ids(pg.findTerms('  - id: otel:x', { slotKeys: true })), [], 'id is not underlined');
  assert.deepStrictEqual(ids(pg.findTerms('a Service implements a Capability', { classes: true })), ['class:Service', 'class:Capability']);
  assert.deepStrictEqual(ids(pg.findTerms('then go to checkout', { labels: true })), [], 'a lone lower-case word is not a name');
  assert.deepStrictEqual(ids(pg.findTerms('then place order', { labels: true, project: 'otel-demo' })), ['otel-demo:capability/place-order']);
  assert.deepStrictEqual(ids(pg.findTerms('The Shopping cart feature', { labels: true, project: 'otel-demo' })), ['otel-demo:feature/manage-cart']);
  assert.deepStrictEqual(ids(pg.findTerms('Checkout', { labels: true, project: 'eshop' })), ['eshop:feature/place-order']);
});

test('mapFile walks a path up to its features and owners', () => {
  const m = pg.mapFile('src/checkout/main.go', 'otel-demo');
  assert.strictEqual(m.module.id, 'otel-demo:module/checkout');
  assert.deepStrictEqual(m.services.map((s) => s.id), ['otel-demo:service/checkout']);
  assert.ok(m.capabilities.find((c) => c.id === 'otel-demo:capability/place-order' && c.entry));
  assert.ok(m.features.some((f) => f.l === 'Checkout'));
  assert.ok(m.owners.length >= 1);
  assert.strictEqual(pg.mapFile('docs/nothing.md', 'otel-demo'), null);
});

test('a repo map adds evidence lines for a file', () => {
  const idx = createIndex(JSON.parse(fs.readFileSync(path.join(ext, 'terms.json'), 'utf8')));
  idx.attachRepoMap('otel-demo', { files: { 'src/checkout/kafka/producer.go': { anchor: 'module/checkout', evidence_for: [{ node: 'topic/orders', label: 'orders', line: 25 }], lines: 40 } } });
  const m = idx.mapFile('src/checkout/kafka/producer.go', 'otel-demo');
  assert.strictEqual(m.evidence[0].node.id, 'otel-demo:topic/orders');
  assert.strictEqual(m.evidence[0].line, 25);
  assert.strictEqual(m.lines, 40);
});

test('cards: chain from feature to code, groups both ways, picture', () => {
  const c = pg.card(pg.resolve('otel:service/cart'));
  assert.deepStrictEqual(c.chain.map((s) => s.t), ['Feature', 'Capability', 'Service', 'Module']);
  assert.ok(c.groups.find((g) => g.rel === 'depends on' && g.dir === 'out'));
  assert.ok(c.groups.find((g) => g.rel === 'needed by' && g.dir === 'in'));
  const svg = pg.neighbourhoodSvg(pg.resolve('otel:service/cart'));
  assert.match(svg, /^<svg[^>]+viewBox/);
  assert.match(svg, /data-id="otel-demo:service\/frontend"/);
  const cls = pg.card(pg.resolve('Capability'));
  assert.ok(cls.slots.find((s) => s.name === 'implemented_by' && s.required));
  assert.strictEqual(cls.facts.find(([k]) => k === 'instances')[1], '18');
});

test('every node and class with a source points at a line that names it', () => {
  const root = path.resolve(ext, '..');
  for (const n of pg.data.nodes.filter((x) => x.src)) {
    const line = fs.readFileSync(path.join(root, n.src.file), 'utf8').split('\n')[n.src.line - 1];
    assert.ok(line.includes(n.id.split(':').slice(1).join(':')), `${n.id} -> ${n.src.file}:${n.src.line}`);
  }
  for (const [k, c] of Object.entries(pg.data.classes)) {
    const line = fs.readFileSync(path.join(root, c.src.file), 'utf8').split('\n')[c.src.line - 1];
    assert.match(line, new RegExp(`^  ${k}:`));
  }
});

test('the copies in each extension match the core', () => {
  for (const f of ['graph-core.js', 'card-html.js']) {
    const core = fs.readFileSync(path.join(ext, 'core', f), 'utf8');
    for (const t of ['vscode/lib', 'browser/lib']) assert.strictEqual(fs.readFileSync(path.join(ext, t, f), 'utf8'), core, `${t}/${f}: run node ext/scripts/sync-core.js`);
  }
  const terms = fs.readFileSync(path.join(ext, 'terms.json'), 'utf8').trim();
  assert.ok(fs.readFileSync(path.join(ext, 'browser', 'data', 'terms.js'), 'utf8').includes(terms), 'browser/data/terms.js is stale');
});
