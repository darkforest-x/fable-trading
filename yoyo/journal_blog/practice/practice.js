(() => {
  'use strict';

  const theme = document.getElementById('theme');
  const root = document.documentElement;
  theme.hidden = false;
  theme.setAttribute('aria-pressed', String(root.dataset.theme === 'dark'));
  theme.addEventListener('click', () => {
    const dark = root.dataset.theme !== 'dark';
    root.dataset.theme = dark ? 'dark' : 'light';
    theme.setAttribute('aria-pressed', String(dark));
    try { localStorage.setItem('spike-theme', root.dataset.theme); } catch {}
  });

  const stages = [...document.querySelectorAll('.chapter')];
  const index = document.getElementById('stage-nav');
  const links = [...index.querySelectorAll('a')];
  const scenarios = [...document.querySelectorAll('details.scenario')];
  const compactQuery = matchMedia('(max-width: 860px)');
  const reduceMotionQuery = matchMedia('(prefers-reduced-motion: reduce)');
  const motionState = new WeakMap();
  const indicator = document.createElement('li');
  indicator.className = 'stage-indicator';
  indicator.setAttribute('aria-hidden', 'true');
  index.prepend(indicator);

  for (const scenario of scenarios) {
    const summary = scenario.querySelector(':scope > summary');
    const body = scenario.querySelector(':scope > .scenario-body');
    if (!summary || !body) continue;
    motionState.set(scenario, { target: scenario.open, animation: null, token: 0 });
    summary.setAttribute('aria-expanded', String(scenario.open));
    summary.addEventListener('click', event => {
      // A summary is the only animated control here. Nested .past details keep
      // their native behavior and never enter this handler.
      if (event.target.closest('a,button,input,select,textarea,[contenteditable="true"]')) return;
      event.preventDefault();
      const state = motionState.get(scenario);
      setScenarioOpen(scenario, !state.target, true);
    });
  }

  let activeStage;
  function updateIndex() {
    if (!stages.length) return;
    const compact = compactQuery.matches;
    const scrollMargin = Number.parseFloat(getComputedStyle(stages[0]).scrollMarginTop);
    const readingLine = compact
      ? Math.max(Number.isFinite(scrollMargin) ? scrollMargin : 70, index.offsetHeight + 8)
      : 40;
    let current = stages[0];
    for (const stage of stages) {
      if (stage.getBoundingClientRect().top > readingLine + 1) break;
      current = stage;
    }
    if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) {
      // A short final chapter cannot always reach the top of the viewport.
      const linked = document.getElementById(location.hash.slice(1))?.closest('.chapter');
      current = linked && linked.getBoundingClientRect().top >= 0 ? linked : stages.at(-1);
    }
    if (activeStage !== current) {
      activeStage = current;
      for (const link of links) {
        if (link.hash !== '#' + current.id) {
          link.removeAttribute('aria-current');
          continue;
        }
        link.setAttribute('aria-current', 'location');
        if (compact) {
          const visible = index.getBoundingClientRect();
          const tab = link.getBoundingClientRect();
          if (tab.right > visible.right) index.scrollLeft += tab.right - visible.right;
          if (tab.left < visible.left) index.scrollLeft -= visible.left - tab.left;
        }
      }
    }
    positionIndicator();
  }
  function positionIndicator() {
    const link = links.find(item => item.getAttribute('aria-current') === 'location');
    if (!link) return;
    const viewport = index.getBoundingClientRect();
    const tab = link.getBoundingClientRect();
    const x = tab.left - viewport.left + index.scrollLeft - index.clientLeft;
    const y = tab.top - viewport.top + index.scrollTop - index.clientTop;
    const values = {
      '--stage-x': `${x}px`,
      '--stage-y': `${y}px`,
      '--stage-w': `${tab.width}px`,
      '--stage-h': `${tab.height}px`,
    };
    for (const [property, value] of Object.entries(values)) {
      if (indicator.style.getPropertyValue(property) !== value) indicator.style.setProperty(property, value);
    }
  }
  let scheduled = false;
  function scheduleIndex() {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      updateIndex();
    });
  }

  function scenarioParts(scenario) {
    return {
      summary: scenario.querySelector(':scope > summary'),
      body: scenario.querySelector(':scope > .scenario-body'),
    };
  }
  function clearMotionStyles(body) {
    body.style.removeProperty('height');
    body.style.removeProperty('opacity');
    body.style.removeProperty('overflow');
    body.removeAttribute('inert');
    body.removeAttribute('aria-hidden');
  }
  function settleScenario(scenario, state, open) {
    const { summary, body } = scenarioParts(scenario);
    if (!summary || !body) return;
    state.token++;
    state.animation?.cancel();
    state.animation = null;
    state.target = open;
    scenario.open = open;
    scenario.removeAttribute('data-motion');
    clearMotionStyles(body);
    summary.setAttribute('aria-expanded', String(open));
    scheduleIndex();
  }
  function naturalHeight(body) {
    const style = getComputedStyle(body);
    return body.scrollHeight + (parseFloat(style.borderTopWidth) || 0) + (parseFloat(style.borderBottomWidth) || 0);
  }
  function setScenarioOpen(scenario, open, animate) {
    const state = motionState.get(scenario);
    const { summary, body } = scenarioParts(scenario);
    if (!state || !summary || !body) return;
    if (state.target === open && (state.animation || scenario.open === open)) return;

    const wasOpen = scenario.open;
    const fromHeight = wasOpen ? body.getBoundingClientRect().height : 0;
    const opacityValue = wasOpen ? Number.parseFloat(getComputedStyle(body).opacity) : 0;
    const fromOpacity = Number.isFinite(opacityValue) ? opacityValue : (wasOpen ? 1 : 0);
    state.target = open;
    state.token++;
    const token = state.token;
    state.animation?.cancel();
    state.animation = null;
    summary.setAttribute('aria-expanded', String(open));

    if (!open && body.contains(document.activeElement)) summary.focus({ preventScroll: true });
    if (open) {
      scenario.open = true;
      body.removeAttribute('inert');
      body.removeAttribute('aria-hidden');
    } else {
      body.setAttribute('inert', '');
      body.setAttribute('aria-hidden', 'true');
    }

    if (!animate || reduceMotionQuery.matches || typeof body.animate !== 'function') {
      settleScenario(scenario, state, open);
      return;
    }

    scenario.dataset.motion = open ? 'opening' : 'closing';
    const startHeight = Math.max(0, fromHeight);
    const endHeight = open ? naturalHeight(body) : 0;
    const startOpacity = Math.min(1, Math.max(0, fromOpacity));
    const endOpacity = open ? 1 : 0;
    body.style.height = `${startHeight}px`;
    body.style.opacity = String(startOpacity);
    body.style.overflow = 'hidden';
    // Commit the measured reversal point before WAAPI takes over the style.
    body.getBoundingClientRect();
    const travel = Math.abs(endHeight - startHeight);
    const duration = Math.max(110, Math.min(330, 330 * travel / Math.max(startHeight, endHeight, 1)));
    const animation = body.animate(
      [
        { height: `${startHeight}px`, opacity: startOpacity },
        { height: `${endHeight}px`, opacity: endOpacity },
      ],
      { duration, easing: 'cubic-bezier(.22,.61,.36,1)', fill: 'both' },
    );
    state.animation = animation;
    animation.finished.then(() => {
      if (state.token !== token || state.target !== open) return;
      state.animation = null;
      if (!open) scenario.open = false;
      scenario.removeAttribute('data-motion');
      clearMotionStyles(body);
      summary.setAttribute('aria-expanded', String(open));
      animation.cancel();
      scheduleIndex();
    }).catch(() => {});
  }

  function openLinkedScenario(initial = false) {
    const target = document.getElementById(location.hash.slice(1));
    if (target?.classList.contains('scenario')) {
      setScenarioOpen(target, true, !initial);
      target.scrollIntoView();
    }
    scheduleIndex();
  }

  function settleForReducedMotion(event) {
    if (!event.matches) return;
    for (const scenario of scenarios) {
      const state = motionState.get(scenario);
      if (state?.animation) settleScenario(scenario, state, state.target);
    }
  }
  if (typeof reduceMotionQuery.addEventListener === 'function') {
    reduceMotionQuery.addEventListener('change', settleForReducedMotion);
  } else {
    reduceMotionQuery.addListener?.(settleForReducedMotion);
  }

  window.addEventListener('hashchange', () => openLinkedScenario(false));
  window.addEventListener('scroll', scheduleIndex, { passive: true });
  window.addEventListener('resize', () => {
    for (const scenario of scenarios) {
      const state = motionState.get(scenario);
      if (state?.animation) settleScenario(scenario, state, state.target);
    }
    activeStage = undefined;
    scheduleIndex();
  });
  index.addEventListener('scroll', positionIndicator, { passive: true });
  document.addEventListener('toggle', scheduleIndex, true);

  if (typeof ResizeObserver === 'function') {
    const layoutObserver = new ResizeObserver(() => scheduleIndex());
    layoutObserver.observe(index);
    for (const link of links) layoutObserver.observe(link);
    for (const stage of stages) layoutObserver.observe(stage);
  }
  if (document.fonts) {
    document.fonts.ready.then(() => {
      activeStage = undefined;
      scheduleIndex();
    }).catch(() => {});
    document.fonts.addEventListener?.('loadingdone', () => {
      activeStage = undefined;
      scheduleIndex();
    });
  }

  openLinkedScenario(true);
})();
