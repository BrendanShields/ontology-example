'use strict';
(async () => {
  const $ = (s) => document.querySelector(s);
  const defaults = { underline: true, labels: true, fileBar: true };
  const settings = Object.assign({}, defaults, (await chrome.storage.sync.get('settings')).settings || {});
  for (const k of Object.keys(defaults)) {
    $('#' + k).checked = settings[k];
    $('#' + k).addEventListener('change', () => { settings[k] = $('#' + k).checked; chrome.storage.sync.set({ settings }); });
  }
  const describe = async () => {
    const { terms } = await chrome.storage.local.get('terms');
    const d = terms || self.PG_TERMS;
    const s = ProductGraph.createIndex(d).stats();
    $('#src').textContent = `${terms ? 'Loaded file' : 'Built-in graph'}: ${s.nodes} nodes, ${s.edges} edges, ${s.classes} classes, products ${Object.values(d.projects).map((p) => p.title).join(', ')}.`;
  };
  $('#file').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const data = JSON.parse(await f.text());
      if (!data.nodes || !data.classes) throw new Error('not a terms.json');
      await chrome.storage.local.set({ terms: data });
    } catch (err) {
      $('#src').textContent = `Could not load ${f.name}: ${err.message}`;
      return;
    }
    describe();
  });
  $('#reset').addEventListener('click', async () => { await chrome.storage.local.remove('terms'); describe(); });
  describe();
})();
