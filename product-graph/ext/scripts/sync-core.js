// Copy the shared core into each extension, and the term index into the browser
// extension, so each folder loads on its own (VS Code: F5 or vsce package;
// Chrome: Load unpacked). Run after pg/term_index.py:  node ext/scripts/sync-core.js
'use strict';
const fs = require('fs');
const path = require('path');

const ext = path.resolve(__dirname, '..');
const core = ['graph-core.js', 'card-html.js'];
for (const target of ['vscode/lib', 'browser/lib']) {
  fs.mkdirSync(path.join(ext, target), { recursive: true });
  for (const f of core) fs.copyFileSync(path.join(ext, 'core', f), path.join(ext, target, f));
}
const terms = fs.readFileSync(path.join(ext, 'terms.json'), 'utf8').trim();
fs.mkdirSync(path.join(ext, 'browser', 'data'), { recursive: true });
fs.writeFileSync(path.join(ext, 'browser', 'data', 'terms.js'), `// Generated from ext/terms.json by pg/term_index.py. Do not edit.\nself.PG_TERMS = ${terms};\n`);
console.log('synced core into vscode/lib, browser/lib; terms into browser/data/terms.js');
