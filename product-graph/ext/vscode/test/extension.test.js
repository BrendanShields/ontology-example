// Drives extension.js against the real terms.json through a vscode stand-in.
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const Module = require('module');
const fs = require('fs');
const os = require('os');
const path = require('path');
const stub = require('./vscode-stub.js');

const origResolve = Module._resolveFilename;
Module._resolveFilename = function (req, ...rest) { return req === 'vscode' ? 'vscode' : origResolve.call(this, req, ...rest); };
require.cache.vscode = { id: 'vscode', filename: 'vscode', loaded: true, exports: stub.vscode };

const ext = path.resolve(__dirname, '..', '..');
const pgRoot = path.resolve(ext, '..');
// A workspace with the graph (product-graph/) and a fake OTel Demo checkout beside it.
const ws = fs.mkdtempSync(path.join(os.tmpdir(), 'pgws-'));
fs.symlinkSync(pgRoot, path.join(ws, 'product-graph'));
const otel = path.join(ws, 'opentelemetry-demo');
fs.mkdirSync(path.join(otel, '.git'), { recursive: true });
fs.writeFileSync(path.join(otel, '.git', 'config'), '[remote "origin"]\n\turl = https://github.com/open-telemetry/opentelemetry-demo.git\n');
fs.mkdirSync(path.join(otel, 'src', 'cart', 'src'), { recursive: true });
const cartFile = path.join(otel, 'src', 'cart', 'src', 'CartService.cs');
fs.writeFileSync(cartFile, 'namespace cart.services;\npublic class CartService {}\n');
stub.setRoot(ws);

let api;
const until = async (f) => { for (let i = 0; i < 50 && !f(); i++) await new Promise((r) => setTimeout(r, 20)); };

test('activates and loads the term index', async () => {
  api = require('../extension.js').activate({ subscriptions: [] });
  await until(() => api.index);
  assert.ok(api.index, 'index loaded');
  assert.ok(api.index.stats().nodes > 100);
  for (const c of ['productGraph.find', 'productGraph.show', 'productGraph.showFile', 'productGraph.openSource']) assert.ok(stub.registered.commands[c], c);
});

test('hover on a node id in a project yaml shows its card and picture', () => {
  const d = stub.doc(path.join(pgRoot, 'projects', 'otel-demo', 'product.yaml'), 'yaml');
  const line = [...Array(d.lineCount).keys()].find((i) => d.lineAt(i).text.includes('- otel:service/checkout'));
  const col = d.lineAt(line).text.indexOf('otel:service/checkout') + 3;
  const h = stub.registered.hover[0].provideHover(d, new stub.vscode.Position(line, col));
  assert.ok(h, 'hover');
  const md = h.contents.value;
  assert.match(md, /SERVICE/);
  assert.match(md, /\*\*checkout\*\*/);
  assert.match(md, /data:image\/svg\+xml;base64,/);
  assert.match(md, /Go to definition/);
});

test('hover on a slot key and on a class name', () => {
  const d = stub.doc(path.join(pgRoot, 'projects', 'otel-demo', 'product.yaml'), 'yaml');
  const line = [...Array(d.lineCount).keys()].find((i) => /^\s+entry_service:/.test(d.lineAt(i).text));
  const col = d.lineAt(line).text.indexOf('entry_service') + 2;
  const h = stub.registered.hover[0].provideHover(d, new stub.vscode.Position(line, col));
  assert.match(h.contents.value, /SLOT/);
  assert.match(h.contents.value, /carries the Capability out/);
  const rq = stub.doc(path.join(pgRoot, 'cq', 'CQ-06-who-owns-a-path.rq'), 'sparql');
  const l2 = [...Array(rq.lineCount).keys()].find((i) => rq.lineAt(i).text.includes('pg:Ownership'));
  const h2 = stub.registered.hover[0].provideHover(rq, new stub.vscode.Position(l2, rq.lineAt(l2).text.indexOf('pg:Ownership') + 4));
  assert.match(h2.contents.value, /CLASS/);
});

test('go to definition lands on the line that defines the node', () => {
  const d = stub.doc(path.join(pgRoot, 'projects', 'otel-demo', 'product.yaml'), 'yaml');
  const line = [...Array(d.lineCount).keys()].find((i) => d.lineAt(i).text.includes('entry_service: otel:service/cart'));
  const loc = stub.registered.definition[0].provideDefinition(d, new stub.vscode.Position(line, d.lineAt(line).text.indexOf('otel:') + 2));
  assert.ok(loc, 'location');
  const target = fs.readFileSync(loc.uri.fsPath, 'utf8').split('\n')[loc.range.start.line];
  assert.match(target, /id: otel:service\/cart\b/);
});

test('a product source file gets its place in the product', () => {
  const d = stub.doc(cartFile, 'csharp');
  const ctx = api.fileContext(d.uri);
  assert.deepStrictEqual([ctx.project, ctx.rel], ['otel-demo', 'src/cart/src/CartService.cs']);
  const lenses = stub.registered.codeLens[0].provideCodeLenses(d).map((l) => l.command.title);
  assert.ok(lenses.some((t) => t.includes('Shopping cart')), lenses.join(' | '));
  assert.ok(lenses.some((t) => t.includes('Manage cart ★')), 'entry capability starred');
  assert.ok(lenses.some((t) => t.includes('$(server-process) cart')));
  stub.vscode.window.activeTextEditor = { document: d };
  const tree = stub.registered.trees['productGraph.file'].getChildren();
  assert.deepStrictEqual(tree.slice(0, 4).map((i) => i.label), ['Features', 'Capabilities', 'Services', 'Module']);
});

test('the browse tree lists the ontology and every type', () => {
  const top = stub.registered.trees['productGraph.browse'].getChildren().map((i) => i.label);
  assert.strictEqual(top[0], 'Ontology');
  for (const t of ['Feature', 'Capability', 'Service', 'Module']) assert.ok(top.includes(t), t);
});
