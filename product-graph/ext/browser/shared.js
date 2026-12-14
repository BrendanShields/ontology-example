// Loads the index for the popup and the options page: a term file the person
// loaded in Options wins over the one built into the extension.
'use strict';
async function loadIndex() {
  let data = self.PG_TERMS;
  try {
    const got = await chrome.storage.local.get('terms');
    if (got && got.terms && got.terms.nodes) data = got.terms;
  } catch (e) { /* not in an extension page */ }
  return ProductGraph.createIndex(data);
}

/** owner/repo/path of a GitHub blob or tree URL, or null. */
function githubPath(url) {
  const m = /^https:\/\/github\.com\/([^/]+)\/([^/]+)\/(?:blob|tree)\/[^/]+\/?(.*)$/.exec(url || '');
  return m ? { repo: `https://github.com/${m[1]}/${m[2]}`.toLowerCase(), path: decodeURIComponent(m[3].split(/[?#]/)[0]) } : null;
}

function projectForRepo(idx, repo) {
  for (const [p, info] of Object.entries(idx.projects)) if ((info.repository || '').toLowerCase().replace(/\.git$/, '') === repo) return p;
  return null;
}
