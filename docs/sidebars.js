// @ts-check
/**
 * Two sidebars projected from ONE corpus (docs/docs/). Each page declares
 * `audience: basic | advanced | both` in its frontmatter; `both` pages appear
 * in each sidebar. No duplicated tree, no second docs instance.
 */
import fs from 'node:fs';
import path from 'node:path';

const DOCS_DIR = path.resolve(__dirname, 'docs');

/** Minimal frontmatter reader (scalar `key: value` lines only). */
function readFrontmatter(file) {
  const text = fs.readFileSync(file, 'utf8');
  const m = text.match(/^---\n([\s\S]*?)\n---\n/);
  const fm = {};
  if (m) {
    for (const line of m[1].split('\n')) {
      const kv = line.match(/^([A-Za-z][\w-]*):\s*(.*)$/);
      if (kv) fm[kv[1]] = kv[2].trim().replace(/^['"]|['"]$/g, '');
    }
  }
  return fm;
}

function categoryMeta(dir, fallbackLabel) {
  try {
    const cat = JSON.parse(fs.readFileSync(path.join(dir, '_category_.json'), 'utf8'));
    return { label: cat.label || fallbackLabel, position: cat.position ?? Number.MAX_SAFE_INTEGER };
  } catch {
    return { label: fallbackLabel, position: Number.MAX_SAFE_INTEGER };
  }
}

/** Recursively collect sidebar items under `dir`, keeping one node per doc. */
function collectItems(dir, prefix, mode, items) {
  const entries = fs.readdirSync(dir, { withFileTypes: true })
    .filter((e) => !e.name.startsWith('_') && !e.name.startsWith('.'))
  const docs = [];
  const dirs = [];
  for (const entry of entries) {
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) dirs.push({ rel, full: path.join(dir, entry.name) });
    else if (entry.name.endsWith('.md')) docs.push({ rel, full: path.join(dir, entry.name) });
  }
  const nodes = [];
  for (const d of docs) {
    const fm = readFrontmatter(d.full);
    const audience = fm.audience || 'both';
    if (audience !== 'both' && audience !== mode) continue;
    nodes.push({
      position: fm.sidebar_position !== undefined ? parseFloat(fm.sidebar_position) : Number.MAX_SAFE_INTEGER,
      item: { type: 'doc', id: d.rel.replace(/\.md$/, ''), ...(fm.sidebar_label ? { label: fm.sidebar_label } : {}) },
    });
  }
  for (const d of dirs) {
    const meta = categoryMeta(d.full, d.rel.split('/').pop());
    const childItems = [];
    collectItems(d.full, d.rel, mode, childItems);
    if (childItems.length === 0) continue;
    nodes.push({
      position: meta.position,
      item: {
        type: 'category',
        label: meta.label,
        items: childItems,
        collapsible: true,
        collapsed: false,
      },
    });
  }
  nodes.sort((a, b) => a.position - b.position);
  items.push(...nodes.map((n) => n.item));
}

function buildSidebar(mode) {
  const items = [];
  collectItems(DOCS_DIR, '', mode, items);
  return items;
}

/** @type {import('@docusaurus/plugin-content-docs').SidebarsConfig} */
// `basic` is listed last on purpose: Docusaurus assigns a doc found in several
// sidebars to the last one, so `both` pages default to the Basic sidebar while
// advanced-only pages still land in the Advanced one.
const sidebars = {
  advanced: buildSidebar('advanced'),
  basic: buildSidebar('basic'),
};

export default sidebars;
