/* Mobile web copy/selection/callout guard across all routes.
 * Blocks selectstart, copy, cut, and contextmenu on non-editable targets in mobile
 * environments only; never blocks touchstart/pointerdown or desktop interactions. */
(() => {
  'use strict';

  const EDITABLE_SELECTOR = 'input, textarea, [contenteditable=""], [contenteditable="true"], [contenteditable="plaintext-only"]';
  const MOBILE_MEDIA_QUERY = '(hover: none), (pointer: coarse), (max-width: 900px)';
  const MOBILE_MEDIA_QUERIES = ['(hover: none)', '(pointer: coarse)', '(max-width: 900px)'];
  const BLOCKED_EVENTS = ['selectstart', 'copy', 'cut', 'contextmenu'];
  const MOBILE_MAX_WIDTH = 900;

  function toElement(node) {
    if (!node || typeof node !== 'object') return null;
    if (node.nodeType === 1) return node;
    if (node.parentElement) return node.parentElement;
    if (node.parentNode && node.parentNode.nodeType === 1) return node.parentNode;
    if (node.nodeType === undefined && (typeof node.closest === 'function' || typeof node.tagName === 'string')) {
      return node;
    }
    return null;
  }

  function isEditableElement(el) {
    if (!el || typeof el !== 'object') return false;
    const tag = typeof el.tagName === 'string' ? el.tagName.toUpperCase() : '';
    if (tag === 'INPUT' || tag === 'TEXTAREA') return true;
    if (el.isContentEditable === true) return true;
    if (typeof el.getAttribute === 'function') {
      const ce = el.getAttribute('contenteditable');
      if (ce !== null && ce !== undefined) {
        const norm = String(ce).toLowerCase();
        if (norm === 'false') return false;
        if (norm === '' || norm === 'true' || norm === 'plaintext-only') return true;
      }
    }
    if (typeof el.closest === 'function') {
      try {
        const selector = el.isContentEditable === false ? 'input, textarea' : EDITABLE_SELECTOR;
        if (el.closest(selector)) return true;
      } catch (_) {}
    }
    return false;
  }

  function isEditableTarget(target, doc, eventType) {
    const el = toElement(target);
    if (isEditableElement(el)) return true;
    const isClipboardEvent = eventType === 'copy' || eventType === 'cut';
    if (isClipboardEvent && doc && doc.activeElement) {
      const isDocumentRoot = !target || target === doc || target === doc.body || target === doc.documentElement;
      if (isDocumentRoot && isEditableElement(toElement(doc.activeElement))) return true;
    }
    return false;
  }

  function isMobileEnvironment(env) {
    if (!env) return false;
    if (typeof env.matchMedia === 'function') {
      for (const query of MOBILE_MEDIA_QUERIES) {
        try {
          if (env.matchMedia(query)?.matches) return true;
        } catch (_) {}
      }
      try {
        if (env.matchMedia(MOBILE_MEDIA_QUERY)?.matches) return true;
      } catch (_) {}
    }
    const width = Number(env.innerWidth);
    if (Number.isFinite(width) && width > 0 && width <= MOBILE_MAX_WIDTH) return true;
    if (typeof env.matchMedia !== 'function') {
      const maxTouch = Number(env.navigator?.maxTouchPoints);
      if (Number.isFinite(maxTouch) && maxTouch > 0) return true;
    }
    return false;
  }

  function shouldBlockEvent(event, env) {
    if (!event || !isMobileEnvironment(env)) return false;
    const doc = env?.document;
    if (isEditableTarget(event.target, doc, event.type)) return false;
    return true;
  }

  function install(env) {
    const doc = env?.document;
    const listeners = [];
    const handler = (event) => {
      if (shouldBlockEvent(event, env)) {
        event.preventDefault?.();
      }
    };
    if (doc && typeof doc.addEventListener === 'function') {
      for (const type of BLOCKED_EVENTS) {
        doc.addEventListener(type, handler, true);
        listeners.push([type, handler]);
      }
    }
    function uninstall() {
      if (!doc || typeof doc.removeEventListener !== 'function') return;
      for (const [type, fn] of listeners) {
        doc.removeEventListener(type, fn, true);
      }
      listeners.length = 0;
    }
    return {
      isMobile: () => isMobileEnvironment(env),
      isEditableTarget: (target, eventType) => isEditableTarget(target, doc, eventType),
      shouldBlockEvent: (event) => shouldBlockEvent(event, env),
      uninstall,
      events: BLOCKED_EVENTS.slice(),
      editableSelector: EDITABLE_SELECTOR,
      mobileMediaQuery: MOBILE_MEDIA_QUERY,
      mobileMediaQueries: MOBILE_MEDIA_QUERIES.slice(),
    };
  }

  const exported = {
    EDITABLE_SELECTOR,
    MOBILE_MEDIA_QUERY,
    MOBILE_MEDIA_QUERIES,
    BLOCKED_EVENTS,
    MOBILE_MAX_WIDTH,
    isMobileEnvironment,
    isEditableTarget,
    shouldBlockEvent,
    install,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = exported;
  }
  if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    window.SpikeMobileNoCopy = install(window);
  }
})();
