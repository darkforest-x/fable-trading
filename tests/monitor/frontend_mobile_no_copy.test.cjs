'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const STATIC_DIR = path.join(__dirname, '../../yoyo/monitor/static');
const mobileNoCopy = require('../../yoyo/monitor/static/mobile-no-copy.js');

const MOBILE_CSS = fs.readFileSync(path.join(STATIC_DIR, 'mobile-no-copy.css'), 'utf8');
const MOBILE_JS = fs.readFileSync(path.join(STATIC_DIR, 'mobile-no-copy.js'), 'utf8');
const INDEX_HTML = fs.readFileSync(path.join(STATIC_DIR, 'index.html'), 'utf8');
const TERMINAL_CSS = fs.readFileSync(path.join(STATIC_DIR, 'terminal/terminal.css'), 'utf8');
const TERMINAL_CANVAS_JS = fs.readFileSync(path.join(STATIC_DIR, 'terminal/terminal-canvas.js'), 'utf8');

function matchesSimpleSelector(el, selector) {
  if (!el || el.nodeType !== 1) return false;
  const tag = String(el.tagName || '').toLowerCase();
  const attrMatch = selector.match(/^\[([a-z0-9-]+)="([^"]*)"\]$/i);
  if (attrMatch) {
    const [, attrName, expected] = attrMatch;
    const actual = el.getAttribute(attrName);
    return actual !== null && actual !== undefined && String(actual) === expected;
  }
  return tag === selector.toLowerCase();
}

function makeElement(tagName, { attrs = {}, parent = null, isContentEditable } = {}) {
  const normalizedAttrs = new Map(
    Object.entries(attrs).map(([k, v]) => [k.toLowerCase(), String(v)]),
  );
  const el = {
    nodeType: 1,
    tagName: String(tagName).toUpperCase(),
    parentElement: parent,
    parentNode: parent,
    getAttribute(name) {
      const key = String(name).toLowerCase();
      return normalizedAttrs.has(key) ? normalizedAttrs.get(key) : null;
    },
    closest(selectorList) {
      const parts = String(selectorList)
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      let cur = this;
      while (cur) {
        if (parts.some((sel) => matchesSimpleSelector(cur, sel))) return cur;
        cur = cur.parentElement || (cur.parentNode && cur.parentNode.nodeType === 1 ? cur.parentNode : null);
      }
      return null;
    },
  };
  if (isContentEditable !== undefined) {
    el.isContentEditable = isContentEditable;
  }
  return el;
}

function makeTextNode(parent, { useParentNodeOnly = false } = {}) {
  return useParentNodeOnly
    ? { nodeType: 3, parentNode: parent }
    : { nodeType: 3, parentElement: parent, parentNode: parent };
}

function makeEnv({
  matchedQueries = [],
  innerWidth = 1440,
  maxTouchPoints = 0,
  hasMatchMedia = true,
  throwMatchMedia = false,
} = {}) {
  const matchedSet = new Set(matchedQueries);
  const listeners = new Map();
  const body = makeElement('body');
  const documentElement = makeElement('html');
  body.parentElement = documentElement;
  body.parentNode = documentElement;

  const doc = {
    nodeType: 9,
    body,
    documentElement,
    activeElement: body,
    addEventListener(type, fn, capture = false) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push({ fn, capture: Boolean(capture) });
    },
    removeEventListener(type, fn, capture = false) {
      const list = listeners.get(type);
      if (!list) return;
      const cap = Boolean(capture);
      listeners.set(
        type,
        list.filter((entry) => !(entry.fn === fn && entry.capture === cap)),
      );
    },
    dispatch(type, target) {
      const event = {
        type,
        target,
        defaultPrevented: false,
        propagationStopped: false,
        immediatePropagationStopped: false,
        preventDefault() {
          this.defaultPrevented = true;
        },
        stopPropagation() {
          this.propagationStopped = true;
        },
        stopImmediatePropagation() {
          this.immediatePropagationStopped = true;
        },
      };
      for (const entry of (listeners.get(type) || []).slice()) {
        entry.fn(event);
      }
      return event;
    },
  };

  const env = {
    document: doc,
    innerWidth,
    navigator: { maxTouchPoints },
  };
  if (hasMatchMedia) {
    env.matchMedia = (query) => {
      if (throwMatchMedia) throw new Error('matchMedia unavailable');
      return { matches: matchedSet.has(query) };
    };
  }
  return { env, doc, body, documentElement, listeners };
}

test('mobile-no-copy.css guards mobile selection/callout, exempts editables after base rule, and stays bundle-safe', () => {
  const mediaHeader = /@media\s*\(hover:\s*none\),\s*\(pointer:\s*coarse\),\s*\(max-width:\s*900px\)\s*\{/;
  assert.match(MOBILE_CSS, mediaHeader, 'must scope anti-copy CSS inside mobile media query');

  const mediaStart = MOBILE_CSS.search(mediaHeader);
  const beforeMedia = MOBILE_CSS.slice(0, mediaStart).replace(/\/\*[\s\S]*?\*\//g, '').trim();
  assert.equal(beforeMedia, '', 'must not declare unconditional desktop user-select rules outside @media');

  const blockNone = MOBILE_CSS.match(
    /html,\s*body,\s*body \*,\s*body \*::before,\s*body \*::after\s*\{([\s\S]*?)\}/,
  );
  assert.ok(blockNone, 'base mobile no-select rule block must exist');
  assert.match(blockNone[1], /\buser-select:\s*none\s*;/);
  assert.match(blockNone[1], /-webkit-user-select:\s*none\s*;/);
  assert.match(blockNone[1], /-webkit-touch-callout:\s*none\s*;/);
  assert.match(blockNone[1], /-webkit-user-drag:\s*none\s*;/);

  const blockEditable = MOBILE_CSS.match(
    /body input,[\s\S]*?body textarea,[\s\S]*?body \[contenteditable=""\],[\s\S]*?body \[contenteditable="true"\],[\s\S]*?body \[contenteditable="plaintext-only"\],[\s\S]*?body \[contenteditable=""\] \*,[\s\S]*?body \[contenteditable="true"\] \*,[\s\S]*?body \[contenteditable="plaintext-only"\] \*\s*\{([\s\S]*?)\}/,
  );
  assert.ok(blockEditable, 'editable exemption rule block must cover input, textarea, contenteditable and descendants');
  assert.match(blockEditable[1], /\buser-select:\s*text\s*;/);
  assert.match(blockEditable[1], /-webkit-user-select:\s*text\s*;/);
  assert.match(blockEditable[1], /-webkit-touch-callout:\s*default\s*;/);

  assert.ok(
    MOBILE_CSS.indexOf(blockEditable[0]) > MOBILE_CSS.indexOf(blockNone[0]),
    'editable exemption must follow the base no-select rule in cascade order',
  );
  assert.doesNotMatch(MOBILE_CSS, /@import\s/, 'must not use @import (would bypass asset_delivery CSS bundling)');
  assert.doesNotMatch(MOBILE_CSS, /url\(/, 'must not contain relative url() references');
});

test('terminal.css and terminal-canvas.js include WebKit anti-selection rules, editable exemptions, and keep touch-action', () => {
  const rootBlock = TERMINAL_CSS.match(/#spike-terminal-root\s*\{([\s\S]*?)\}/);
  assert.ok(rootBlock, '#spike-terminal-root rule must exist');
  assert.match(rootBlock[1], /\buser-select:\s*none\s*;/);
  assert.match(rootBlock[1], /-webkit-user-select:\s*none\s*;/);
  assert.match(rootBlock[1], /-webkit-touch-callout:\s*none\s*;/);

  const terminalEditable = TERMINAL_CSS.match(
    /:where\(#spike-terminal-root\) input,[\s\S]*?:where\(#spike-terminal-root\) textarea,[\s\S]*?:where\(#spike-terminal-root\) \[contenteditable=""\],[\s\S]*?:where\(#spike-terminal-root\) \[contenteditable="true"\],[\s\S]*?:where\(#spike-terminal-root\) \[contenteditable="plaintext-only"\]\s*\{([\s\S]*?)\}/,
  );
  assert.ok(terminalEditable, 'terminal.css must explicitly exempt editable controls');
  assert.match(terminalEditable[1], /\buser-select:\s*text\s*;/);
  assert.match(terminalEditable[1], /-webkit-user-select:\s*text\s*;/);
  assert.match(terminalEditable[1], /-webkit-touch-callout:\s*default\s*;/);

  const canvasStyleMatch = TERMINAL_CANVAS_JS.match(/this\.canvas\.style\.cssText\s*=\s*'([^']+)'/);
  assert.ok(canvasStyleMatch, 'terminal-canvas.js must set inline cssText on canvas');
  const cssText = canvasStyleMatch[1];
  assert.match(cssText, /touch-action:\s*none/);
  assert.match(cssText, /(?:^|;)user-select:\s*none/);
  assert.match(cssText, /-webkit-user-select:\s*none/);
  assert.match(cssText, /-webkit-touch-callout:\s*none/);
  assert.match(cssText, /-webkit-user-drag:\s*none/);
});

test('index.html loads mobile-no-copy.js in boot bundle and mobile-no-copy.css at end of workspace-polish', () => {
  const deferredScriptRe = /<script defer(?:="")? src="\/static\/mobile-no-copy\.js"><\/script>/;
  assert.match(
    INDEX_HTML,
    deferredScriptRe,
    'mobile-no-copy.js must be loaded via <script defer src="/static/mobile-no-copy.js"> without manual ?v= so asset_delivery bundles and versions it',
  );
  assert.doesNotMatch(
    INDEX_HTML,
    /\/static\/mobile-no-copy\.js\?/,
    'must not hardcode query string on deferred mobile-no-copy.js',
  );

  const pageStyleMetaIdx = INDEX_HTML.indexOf('<meta id="workspace-page-style"/>');
  const polishMetaIdx = INDEX_HTML.indexOf('<meta id="workspace-polish"/>');
  const terminalCssIdx = INDEX_HTML.indexOf('href="/static/terminal/terminal.css"');
  const mobileCssMatch = INDEX_HTML.match(
    /<link\b(?=[^>]*\brel="stylesheet")(?=[^>]*\bhref="\/static\/mobile-no-copy\.css")[^>]*>/,
  );

  assert.ok(pageStyleMetaIdx !== -1 && polishMetaIdx > pageStyleMetaIdx, 'index.html cascade meta boundaries must remain intact');
  assert.ok(mobileCssMatch, 'index.html must include mobile-no-copy.css stylesheet');
  const mobileCssIdx = INDEX_HTML.indexOf(mobileCssMatch[0]);
  assert.ok(mobileCssIdx > polishMetaIdx, 'mobile-no-copy.css must sit inside workspace-polish section');
  assert.ok(mobileCssIdx > terminalCssIdx, 'mobile-no-copy.css must load after terminal.css');
});

test('isMobileEnvironment detects mobile media queries, narrow widths, and touch fallback without misclassifying desktop', () => {
  const { isMobileEnvironment, MOBILE_MEDIA_QUERY } = mobileNoCopy;

  assert.equal(isMobileEnvironment(null), false);
  assert.equal(isMobileEnvironment(makeEnv({ matchedQueries: ['(hover: none)'], innerWidth: 1200 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ matchedQueries: ['(pointer: coarse)'], innerWidth: 1200 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ matchedQueries: ['(max-width: 900px)'], innerWidth: 1200 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ matchedQueries: [MOBILE_MEDIA_QUERY], innerWidth: 1200 }).env), true);

  // Viewport width boundary (900 mobile vs 901 desktop)
  assert.equal(isMobileEnvironment(makeEnv({ innerWidth: 390 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ innerWidth: 900 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ innerWidth: 901 }).env), false);

  // Regular desktop and touch-capable desktop (matchMedia available & all false, width > 900) stay desktop
  assert.equal(isMobileEnvironment(makeEnv({ innerWidth: 1440, maxTouchPoints: 0 }).env), false);
  assert.equal(isMobileEnvironment(makeEnv({ innerWidth: 1440, maxTouchPoints: 5 }).env), false);

  // Without matchMedia, fall back to maxTouchPoints > 0
  assert.equal(isMobileEnvironment(makeEnv({ hasMatchMedia: false, innerWidth: 1280, maxTouchPoints: 5 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ hasMatchMedia: false, innerWidth: 1280, maxTouchPoints: 0 }).env), false);

  // matchMedia exception is non-fatal and falls back to innerWidth
  assert.equal(isMobileEnvironment(makeEnv({ throwMatchMedia: true, innerWidth: 390 }).env), true);
  assert.equal(isMobileEnvironment(makeEnv({ throwMatchMedia: true, innerWidth: 1440 }).env), false);
});

test('mobile mode blocks copy/cut/selectstart/contextmenu on non-editable targets without touching pointer or touch events', () => {
  const { env, doc, body, listeners } = makeEnv({ matchedQueries: ['(pointer: coarse)'], innerWidth: 390 });
  const guard = mobileNoCopy.install(env);

  assert.deepEqual([...listeners.keys()].sort(), ['contextmenu', 'copy', 'cut', 'selectstart']);
  for (const type of ['selectstart', 'copy', 'cut', 'contextmenu']) {
    assert.equal(listeners.get(type).length, 1);
    assert.equal(listeners.get(type)[0].capture, true, `${type} must listen in capture phase`);
  }
  for (const gesture of ['touchstart', 'touchmove', 'touchend', 'pointerdown', 'pointermove', 'click']) {
    assert.equal(listeners.has(gesture), false, `must never register ${gesture} listener`);
  }

  const label = makeElement('span', { parent: body });
  const textInLabel = makeTextNode(label);
  const textParentNodeOnly = makeTextNode(label, { useParentNodeOnly: true });
  const canvas = makeElement('canvas', { parent: body });
  const button = makeElement('button', { parent: body });

  for (const target of [label, textInLabel, textParentNodeOnly, canvas, button]) {
    for (const type of ['selectstart', 'copy', 'cut', 'contextmenu']) {
      const ev = doc.dispatch(type, target);
      assert.equal(ev.defaultPrevented, true, `mobile ${type} on ${target.tagName || 'Text'} must be prevented`);
      assert.equal(ev.propagationStopped, false, `mobile ${type} must not stopPropagation`);
      assert.equal(ev.immediatePropagationStopped, false, `mobile ${type} must not stopImmediatePropagation`);
    }
  }

  guard.uninstall();
});

test('mobile mode exempts input, textarea, contenteditable (and descendants) while blocking contenteditable="false"', () => {
  const { env, doc, body } = makeEnv({ matchedQueries: ['(hover: none)'], innerWidth: 390 });
  const guard = mobileNoCopy.install(env);

  const input = makeElement('input', { attrs: { type: 'search' }, parent: body });
  const inputText = makeTextNode(input);
  const textarea = makeElement('textarea', { parent: body });
  const textareaText = makeTextNode(textarea);
  const ceEmpty = makeElement('div', { attrs: { contenteditable: '' }, parent: body });
  const ceTrue = makeElement('div', { attrs: { contenteditable: 'true' }, parent: body });
  const cePlain = makeElement('div', { attrs: { contenteditable: 'plaintext-only' }, parent: body });
  const ceChildSpan = makeElement('span', { parent: ceTrue });
  const ceChildText = makeTextNode(ceChildSpan);
  const cePropOnly = makeElement('div', { parent: body, isContentEditable: true });

  for (const target of [
    input,
    inputText,
    textarea,
    textareaText,
    ceEmpty,
    ceTrue,
    cePlain,
    ceChildSpan,
    ceChildText,
    cePropOnly,
  ]) {
    for (const type of ['selectstart', 'copy', 'cut', 'contextmenu']) {
      const ev = doc.dispatch(type, target);
      assert.equal(
        ev.defaultPrevented,
        false,
        `editable target (${target.tagName || 'Text'}) must allow ${type} on mobile`,
      );
    }
  }

  // Explicit contenteditable="false" (even nested inside contenteditable="true") must still be blocked
  const ceFalseDirect = makeElement('div', { attrs: { contenteditable: 'false' }, parent: ceTrue, isContentEditable: false });
  const ceFalseChild = makeElement('span', { parent: ceFalseDirect, isContentEditable: false });
  for (const target of [ceFalseDirect, ceFalseChild]) {
    for (const type of ['selectstart', 'copy', 'cut', 'contextmenu']) {
      const ev = doc.dispatch(type, target);
      assert.equal(ev.defaultPrevented, true, `contenteditable="false" subtree must still block ${type}`);
    }
  }

  // Document/body-targeted copy/cut honors focused editable activeElement, while selectstart/contextmenu on body stay blocked
  doc.activeElement = input;
  for (const rootTarget of [doc, body, doc.documentElement]) {
    assert.equal(doc.dispatch('copy', rootTarget).defaultPrevented, false);
    assert.equal(doc.dispatch('cut', rootTarget).defaultPrevented, false);
    assert.equal(doc.dispatch('selectstart', rootTarget).defaultPrevented, true);
    assert.equal(doc.dispatch('contextmenu', rootTarget).defaultPrevented, true);
  }
  doc.activeElement = makeElement('div', { parent: body });
  assert.equal(doc.dispatch('copy', body).defaultPrevented, true);
  assert.equal(doc.dispatch('cut', doc).defaultPrevented, true);

  guard.uninstall();
});

test('desktop mode never blocks selection or clipboard events, reacts dynamically to viewport changes, and uninstalls cleanly', () => {
  const { env, doc, body, listeners } = makeEnv({ innerWidth: 1440, maxTouchPoints: 0 });
  const guard = mobileNoCopy.install(env);

  const chartCanvas = makeElement('canvas', { parent: body });
  const paragraph = makeElement('p', { parent: body });
  const textNode = makeTextNode(paragraph);
  const btn = makeElement('button', { parent: body });

  assert.equal(guard.isMobile(), false);
  for (const target of [chartCanvas, paragraph, textNode, btn]) {
    for (const type of ['selectstart', 'copy', 'cut', 'contextmenu']) {
      const ev = doc.dispatch(type, target);
      assert.equal(ev.defaultPrevented, false, `desktop ${type} must never be blocked`);
    }
  }

  // Narrowing viewport activates guard; widening restores desktop behavior
  env.innerWidth = 430;
  assert.equal(guard.isMobile(), true);
  assert.equal(doc.dispatch('copy', paragraph).defaultPrevented, true);

  env.innerWidth = 1280;
  assert.equal(guard.isMobile(), false);
  assert.equal(doc.dispatch('copy', paragraph).defaultPrevented, false);

  // Uninstall removes all capture listeners
  env.innerWidth = 390;
  guard.uninstall();
  for (const type of ['selectstart', 'copy', 'cut', 'contextmenu']) {
    assert.equal(listeners.get(type).length, 0);
  }
  assert.equal(doc.dispatch('selectstart', paragraph).defaultPrevented, false);
  assert.equal(doc.dispatch('copy', textNode).defaultPrevented, false);
});

test('browser script auto-installs window.SpikeMobileNoCopy without CommonJS module', () => {
  const { env, doc, body } = makeEnv({ matchedQueries: ['(pointer: coarse)'], innerWidth: 390 });
  vm.runInNewContext(MOBILE_JS, { window: env, document: doc });

  assert.ok(env.SpikeMobileNoCopy, 'window.SpikeMobileNoCopy should be mounted in browser context');
  assert.equal(env.SpikeMobileNoCopy.isMobile(), true);

  const div = makeElement('div', { parent: body });
  const input = makeElement('input', { parent: body });
  assert.equal(doc.dispatch('selectstart', div).defaultPrevented, true);
  assert.equal(doc.dispatch('copy', div).defaultPrevented, true);
  assert.equal(doc.dispatch('contextmenu', div).defaultPrevented, true);
  assert.equal(doc.dispatch('selectstart', input).defaultPrevented, false);
  assert.equal(doc.dispatch('copy', input).defaultPrevented, false);
});
