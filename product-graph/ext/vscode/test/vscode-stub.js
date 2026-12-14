// A small stand-in for the vscode module: enough of the API for extension.js to
// activate and for the tests to call its providers. Records what was registered.
'use strict';
const path = require('path');
const fs = require('fs');

const registered = { hover: [], definition: [], references: [], codeLens: [], trees: {}, commands: {} };
let workspaceRoot = null;
let config = {};

class Position { constructor(line, character) { this.line = line; this.character = character; } }
class Range {
  constructor(a, b, c, d) {
    if (a instanceof Position) { this.start = a; this.end = b; } else { this.start = new Position(a, b); this.end = new Position(c, d); }
  }
}
class Location { constructor(uri, pos) { this.uri = uri; this.range = pos instanceof Range ? pos : new Range(pos, pos); } }
class MarkdownString { constructor(v) { this.value = v || ''; } appendMarkdown(s) { this.value += s; return this; } }
class Hover { constructor(contents, range) { this.contents = contents; this.range = range; } }
class CodeLens { constructor(range, command) { this.range = range; this.command = command; } }
class EventEmitter { constructor() { this.l = []; this.event = (f) => { this.l.push(f); return { dispose() {} }; }; } fire(x) { this.l.forEach((f) => f(x)); } }
class TreeItem { constructor(label, state) { this.label = label; this.collapsibleState = state; } }
class ThemeIcon { constructor(id, color) { this.id = id; this.color = color; } }
class ThemeColor { constructor(id) { this.id = id; } }
const Uri = { file: (p) => ({ scheme: 'file', fsPath: p, path: p }) };

function doc(file, languageId) {
  const text = fs.readFileSync(file, 'utf8');
  const lines = text.split('\n');
  return {
    uri: Uri.file(file), fileName: file, languageId, lineCount: lines.length,
    lineAt: (i) => ({ text: lines[i] }),
    getText: () => text,
  };
}

const disposable = { dispose() {} };
const vscode = {
  Position, Range, Location, MarkdownString, Hover, CodeLens, EventEmitter, TreeItem, ThemeIcon, ThemeColor, Uri,
  TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 },
  StatusBarAlignment: { Left: 1 }, ViewColumn: { Beside: -2 },
  ColorThemeKind: { Light: 1, Dark: 2, HighContrast: 3 },
  languages: {
    registerHoverProvider: (s, p) => { registered.hover.push(p); return disposable; },
    registerDefinitionProvider: (s, p) => { registered.definition.push(p); return disposable; },
    registerReferenceProvider: (s, p) => { registered.references.push(p); return disposable; },
    registerCodeLensProvider: (s, p) => { registered.codeLens.push(p); return disposable; },
  },
  window: {
    activeTextEditor: null, visibleTextEditors: [], activeColorTheme: { kind: 2 },
    createOutputChannel: () => ({ appendLine: (s) => registered.log = (registered.log || []).concat(s) }),
    createTextEditorDecorationType: () => disposable,
    createStatusBarItem: () => ({ show() { this.shown = true; }, hide() { this.shown = false; }, dispose() {} }),
    registerTreeDataProvider: (id, p) => { registered.trees[id] = p; return disposable; },
    onDidChangeActiveTextEditor: () => disposable, onDidChangeTextEditorVisibleRanges: () => disposable,
    onDidChangeVisibleTextEditors: () => disposable, onDidChangeActiveColorTheme: () => disposable,
    showInformationMessage: () => {}, showWarningMessage: () => {},
  },
  workspace: {
    get workspaceFolders() { return [{ uri: Uri.file(workspaceRoot) }]; },
    getWorkspaceFolder: (uri) => (uri.fsPath.startsWith(workspaceRoot) ? { uri: Uri.file(workspaceRoot) } : undefined),
    getConfiguration: () => ({ get: (k) => (k in config ? config[k] : { underline: true, matchLabels: 'markdown', codeLens: true, hoverPicture: true, repositories: {}, termsFile: '' }[k]) }),
    findFiles: async (glob) => {
      if (String(glob).includes('terms.json')) {
        const p = path.join(workspaceRoot, 'product-graph', 'ext', 'terms.json');
        return fs.existsSync(p) ? [Uri.file(p)] : [];
      }
      return [];
    },
    createFileSystemWatcher: () => ({ onDidChange() {}, onDidCreate() {}, dispose() {} }),
    onDidChangeTextDocument: () => disposable, onDidChangeConfiguration: () => disposable,
  },
  commands: { registerCommand: (id, f) => { registered.commands[id] = f; return disposable; }, executeCommand: () => {} },
  env: { openExternal: () => {} },
};

module.exports = { vscode, registered, doc, setRoot: (r) => { workspaceRoot = r; }, setConfig: (c) => { config = c; } };
