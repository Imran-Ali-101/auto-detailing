#!/usr/bin/env node
/*
 * Build the static site from data/site.js.
 *
 * data/site.js is the single source of truth for shop facts, brand colours,
 * fonts, packages, reviews and interface labels. Templates live in src/ and
 * support:
 *
 *   {{path.to.value}}
 *   {{#each path}} ... {{/each}}   with {{this}}, {{@index}}, {{@first}}, {{@last}}
 *   {{#if path}} ... {{/if}}
 *   {{#unless path}} ... {{/unless}}
 *   {{> partial-name}}             pulls src/partials/partial-name.html,
 *                                  then partial-name.svg
 *
 * Each template is rendered with a `page` scope: pages.<name> from
 * data/site.js plus `id` and `seo` (falling back to the global seo block).
 * The shared nav gets `current: true` on the item that matches the file.
 *
 * The generated HTML and css/brand.css are committed so the site works on any
 * static host with no build step at request time.
 */

import { readFile, writeFile, readdir, mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import data from './data/site.js';

const root = process.cwd();
const srcDir = join(root, 'src');
const partialDir = join(srcDir, 'partials');
const outDir = join(root, 'public');

/* ---------- derived values ---------- */

const fonts = data.brand.fonts;
const fontHref =
  'https://fonts.googleapis.com/css2?' +
  [fonts.display, fonts.body]
    .map((font) => {
      const family = font.family.replace(/ /g, '+');
      const weights = font.weights.join(';');
      return `family=${family}:wght@${weights}`;
    })
    .join('&') +
  '&display=swap';

const adminLink = ['off', 'staff', 'demo'].includes(data.adminLink) ? data.adminLink : 'off';
const previewEnabled = !data.preview || data.preview.enabled !== false;

const context = {
  ...data,
  previewEnabled: previewEnabled,
  adminLink: adminLink,
  /* A preview link is itself preview UI: no preview, no link. */
  adminLinkDemo: adminLink === 'demo' && previewEnabled,
  adminLinkStaff: adminLink === 'staff',
  adminLinkVisible: adminLink !== 'off',
  year: new Date().getFullYear(),
  brand: {
    ...data.brand,
    fontsHref: fontHref,
    themeColor: data.brand.colors.bone
  }
};

/* ---------- tiny template engine ---------- */

const escapeHtml = (value) =>
  String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

function tokenize(template) {
  const tokens = [];
  let cursor = 0;

  while (cursor < template.length) {
    const start = template.indexOf('{{', cursor);
    if (start === -1) {
      tokens.push({ type: 'text', value: template.slice(cursor) });
      break;
    }

    if (start > cursor) {
      tokens.push({ type: 'text', value: template.slice(cursor, start) });
    }

    const end = template.indexOf('}}', start + 2);
    if (end === -1) {
      throw new Error(`Unclosed tag at character ${start}`);
    }

    tokens.push({ type: 'tag', value: template.slice(start + 2, end).trim() });
    cursor = end + 2;
  }

  return tokens;
}

function parse(tokens) {
  const rootNode = { type: 'root', children: [] };
  const stack = [rootNode];

  for (const token of tokens) {
    const current = stack[stack.length - 1];

    if (token.type === 'text') {
      current.children.push(token);
      continue;
    }

    const tag = token.value;

    if (tag.startsWith('#each ')) {
      const node = { type: 'each', path: tag.slice(6).trim(), children: [] };
      current.children.push(node);
      stack.push(node);
    } else if (tag.startsWith('#if ')) {
      const node = { type: 'if', path: tag.slice(4).trim(), children: [] };
      current.children.push(node);
      stack.push(node);
    } else if (tag.startsWith('#unless ')) {
      const node = { type: 'unless', path: tag.slice(8).trim(), children: [] };
      current.children.push(node);
      stack.push(node);
    } else if (tag === '/each' || tag === '/if' || tag === '/unless') {
      const open = stack.pop();
      const expected = { '/each': 'each', '/if': 'if', '/unless': 'unless' }[tag];
      if (!open || open.type !== expected) {
        throw new Error(`Unexpected closing tag ${tag}`);
      }
    } else {
      current.children.push({ type: 'var', path: tag });
    }
  }

  if (stack.length !== 1) {
    throw new Error(`Unclosed block: ${stack[stack.length - 1].type}`);
  }

  return rootNode;
}

function resolve(path, scope, rootScope) {
  if (path === 'this') {
    if (
      scope !== null &&
      typeof scope === 'object' &&
      Object.prototype.hasOwnProperty.call(scope, 'this')
    ) {
      return scope.this;
    }
    return scope;
  }
  if (path === '@root') return rootScope;
  if (path.startsWith('@root.')) {
    return path
      .slice(6)
      .split('.')
      .reduce((value, key) => (value == null ? undefined : value[key]), rootScope);
  }
  if (path.startsWith('@')) return scope?.[path];

  return path
    .split('.')
    .reduce((value, key) => (value == null ? undefined : value[key]), scope);
}

function renderNodes(nodes, scope, rootScope) {
  let output = '';

  for (const node of nodes) {
    if (node.type === 'text') {
      output += node.value;
      continue;
    }

    if (node.type === 'var') {
      const value = resolve(node.path, scope, rootScope);
      output += value == null ? '' : escapeHtml(value);
      continue;
    }

    const value = resolve(node.path, scope, rootScope);

    if (node.type === 'if') {
      if (value) output += renderNodes(node.children, scope, rootScope);
      continue;
    }

    if (node.type === 'unless') {
      if (!value) output += renderNodes(node.children, scope, rootScope);
      continue;
    }

    if (node.type === 'each') {
      const list = Array.isArray(value) ? value : [];
      list.forEach((item, index) => {
        const itemScope =
          item !== null && typeof item === 'object'
            ? {
                ...item,
                '@index': index,
                '@first': index === 0,
                '@last': index === list.length - 1
              }
            : {
                this: item,
                '@index': index,
                '@first': index === 0,
                '@last': index === list.length - 1
              };
        output += renderNodes(node.children, itemScope, rootScope);
      });
    }
  }

  return output;
}

async function render(template, scope) {
  const withPartials = await expandPartials(template);
  return renderNodes(parse(tokenize(withPartials)).children, scope, context);
}

async function expandPartials(template) {
  const pattern = /\{\{>\s*([\w-]+)\s*\}\}/g;
  let output = template;
  let match;

  while ((match = pattern.exec(output)) !== null) {
    const name = match[1];
    let partial;
    for (const file of [`${name}.html`, `${name}.svg`]) {
      try {
        partial = await readFile(join(partialDir, file), 'utf8');
        break;
      } catch {
        /* try the next extension */
      }
    }
    if (partial == null) {
      throw new Error(`Missing partial src/partials/${name}.html or ${name}.svg`);
    }
    output = output.replace(match[0], partial);
    pattern.lastIndex = 0;
  }

  return output;
}

/* ---------- generated brand stylesheet ---------- */

const kebab = (value) =>
  value.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);

function brandCss() {
  const colorLines = Object.entries(data.brand.colors)
    .map(([name, value]) => `  --brand-${kebab(name)}: ${value};`)
    .join('\n');

  const fontVars = Object.entries(data.brand.fonts)
    .map(
      ([role, font]) =>
        `  --font-${role}: "${font.family}", ${font.fallback};`
    )
    .join('\n');

  return `/* Generated by build.mjs from data/site.js. Do not edit by hand. */

:root {
${colorLines}

${fontVars}
}
`;
}

/* ---------- generated Tailwind theme ---------- */

const fontStack = (font) =>
  [font.family, ...font.fallback.split(',').map((part) => part.trim())]
    .map((part) => `'${part.replace(/["']/g, '')}'`)
    .join(', ');

function tailwindConfig() {
  const colors = data.brand.colors;

  return `/* Generated by build.mjs from data/site.js. Do not edit by hand. */
tailwind.config = {
  corePlugins: {
    preflight: false
  },
  theme: {
    extend: {
      colors: {
        bone: '${colors.bone}',
        paper: '${colors.paper}',
        ink: {
          DEFAULT: '${colors.ink}',
          soft: '${colors.inkSoft}',
          faint: '${colors.inkFaint}'
        },
        teal: {
          DEFAULT: '${colors.teal}',
          deep: '${colors.tealDeep}'
        },
        copper: {
          DEFAULT: '${colors.copper}',
          light: '${colors.copperLight}'
        },
        line: {
          DEFAULT: '${colors.line}',
          strong: '${colors.lineStrong}'
        },
        footer: {
          text: '${colors.footerText}',
          soft: '${colors.footerSoft}'
        }
      },
      fontFamily: {
        display: [${fontStack(data.brand.fonts.display)}],
        body: [${fontStack(data.brand.fonts.body)}]
      },
      borderRadius: {
        sm: '${data.brand.radii.sm}',
        md: '${data.brand.radii.md}',
        lg: '${data.brand.radii.lg}',
        pill: '${data.brand.radii.pill}'
      },
      spacing: {
        gutter: '${data.brand.spacing.gutter}',
        section: '${data.brand.spacing.section}',
        header: '${data.brand.spacing.header}'
      },
      maxWidth: {
        content: '${data.brand.spacing.content}'
      }
    }
  }
};
`;
}

/* ---------- validation ---------- */

const HELPER_FRAGMENTS = [
  '(Absolute /css',
  '(No GSAP'
  /* keep it easy to extend; this list catches instruction notes left as visible text */
];

function validateHtml(file, html) {
  // 1. reject unclosed HTML comments
  let searchIdx = 0;
  while (true) {
    const commentStart = html.indexOf('<!--', searchIdx);
    if (commentStart === -1) break; // no more comments, done
    const gtIdx = html.indexOf('-->', commentStart + 4);
    if (gtIdx === -1) {
      throw new Error(`${file}: unclosed HTML comment`);
    }
    searchIdx = gtIdx + 3;
  }

  // 2. reject known helper fragments appearing as visible text
  for (const fragment of HELPER_FRAGMENTS) {
    if (html.includes(fragment)) {
      throw new Error(`${file}: stray helper text: ${fragment}`);
    }
  }
}

/* ---------- run ---------- */

const files = (await readdir(srcDir)).filter((file) => file.endsWith('.html'));

if (!files.length) {
  throw new Error('No HTML templates found in src/');
}

await mkdir(outDir, { recursive: true });
await mkdir(join(outDir, 'css'), { recursive: true });
await mkdir(join(outDir, 'js'), { recursive: true });

for (const file of files) {
  const template = await readFile(join(srcDir, file), 'utf8');
  const pageId = file.replace(/\.html$/, '');
  const pageData = data.pages?.[pageId] || {};
  const scope = {
    ...context,
    page: {
      ...pageData,
      id: pageId,
      seo: pageData.seo || data.seo
    },
    ui: {
      ...data.ui,
      nav: data.ui.nav.map((item) => ({ ...item, current: item.href === file }))
    }
  };
  const html = (await render(template, scope)).replace(/[ \t]+$/gm, '');

  validateHtml(file, html);

  if (/\{\{[^}]+\}\}/.test(html)) {
    const leftover = html.match(/\{\{[^}]+\}\}/)[0];
    throw new Error(`${file}: unresolved token ${leftover}`);
  }

  await writeFile(join(outDir, file), html, 'utf8');
  console.log(`built ${file}`);
}

const adminDir = join(srcDir, 'admin');
let adminFiles = [];

try {
  adminFiles = (await readdir(adminDir)).filter((file) => file.endsWith('.html'));
} catch {
  /* src/admin does not exist yet - skip silently */
}

for (const file of adminFiles) {
  const template = await readFile(join(adminDir, file), 'utf8');
  const name = file.replace(/\.html$/, '');
  const pageId = `admin-${name}`;
  const pageData = data.pages?.admin?.[name] || {};
  const scope = {
    ...context,
    page: {
      ...pageData,
      id: pageId,
      seo: pageData.seo || data.seo
    },
    ui: {
      ...data.ui,
      nav: data.ui.nav.map((item) => ({ ...item, current: item.href === file }))
    }
  };
  const html = (await render(template, scope)).replace(/[ \t]+$/gm, '');

  validateHtml(file, html);

  if (/\{\{[^}]+\}\}/.test(html)) {
    const leftover = html.match(/\{\{[^}]+\}\}/)[0];
    throw new Error(`admin/${file}: unresolved token ${leftover}`);
  }

  await mkdir(join(outDir, 'admin'), { recursive: true });
  await writeFile(join(outDir, 'admin', file), html, 'utf8');
  console.log(`built admin/${file}`);
}

await writeFile(join(outDir, 'css', 'brand.css'), brandCss(), 'utf8');
console.log('built css/brand.css');

await writeFile(join(outDir, 'js', 'tailwind.config.js'), tailwindConfig(), 'utf8');
console.log('built js/tailwind.config.js');

await mkdir(join(root, 'api'), { recursive: true });

const siteData = {
  trackingPrefix: data.tracking.prefix,
  vehicles: data.quote.vehicles.map((vehicle) => vehicle.id),
  services: data.quote.services.map((service) => service.id),
  packages: data.packages.items.map((item) => item.id),
  timeWindows: data.pages.booking.times.map((slot) => slot.id),
  locationTypes: ['mobile', 'studio'],
  openWeekdays: data.hours
    .filter((row) => !row.closed)
    .flatMap((row) => row.weekdays)
    .sort((a, b) => a - b),
  closedWeekdays: data.hours
    .filter((row) => row.closed)
    .flatMap((row) => row.weekdays)
    .sort((a, b) => a - b)
};

await writeFile(
  join(root, 'api', 'site_data.json'),
  `${JSON.stringify(siteData, null, 2)}\n`,
  'utf8'
);
console.log('built api/site_data.json');
