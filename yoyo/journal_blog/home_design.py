"""Home-only glass presentation for the generated Spike Journal archive.

The transformation is deliberately HTML-in/HTML-out: it leaves article rows,
summary values, links, and search data alone, and never invokes the collector.
It can therefore style an existing dist/index.html without doing an exchange
sync. The normal site builder calls the same function after rendering the home
page so scheduled rebuilds keep the design.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re


_ROOT = Path(__file__).resolve().parent
_GLASS_TOKENS = _ROOT / "practice" / "glass.css"
_STYLE_ID = "spike-journal-home-glass"
_SCRIPT_ID = "spike-journal-home-glass-behavior"

_HOME_INTRO = """<section id="journalHomeIntro" class="journal-home-intro" aria-labelledby="journalHomeTitle">
  <h1 id="journalHomeTitle">实盘交易手记</h1>
  <div class="journal-home-actions">
    <a class="journal-home-handbook" href="/models/">模型与内观</a>
    <a class="journal-home-handbook" href="/timeline/">正确行动手册</a>
  </div>
</section>"""

_HOME_SCRIPT = """<script id="spike-journal-home-glass-behavior">
(() => {
  const root = document.documentElement;
  const filterTray = document.getElementById('homeFilterTabs');
  const tabs = filterTray ? [...filterTray.querySelectorAll('[data-filter]')] : [];
  if (filterTray && tabs.length) {
    const indicator = document.createElement('span');
    indicator.className = 'journal-home-segment-indicator';
    indicator.setAttribute('aria-hidden', 'true');
    filterTray.prepend(indicator);

    const placeIndicator = () => {
      const active = tabs.find(tab => tab.classList.contains('filter-tab-active'));
      if (!active) return;
      const trayBox = filterTray.getBoundingClientRect();
      const tabBox = active.getBoundingClientRect();
      indicator.style.setProperty('--home-tab-x', `${tabBox.left - trayBox.left + filterTray.scrollLeft - filterTray.clientLeft}px`);
      indicator.style.setProperty('--home-tab-y', `${tabBox.top - trayBox.top + filterTray.scrollTop - filterTray.clientTop}px`);
      indicator.style.setProperty('--home-tab-width', `${tabBox.width}px`);
      indicator.style.setProperty('--home-tab-height', `${tabBox.height}px`);
      indicator.classList.add('is-positioned');
    };
    const syncTabs = () => {
      for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.classList.contains('filter-tab-active')));
      requestAnimationFrame(placeIndicator);
    };
    for (const tab of tabs) tab.addEventListener('click', syncTabs);
    filterTray.addEventListener('scroll', placeIndicator, { passive: true });
    window.addEventListener('resize', placeIndicator, { passive: true });
    if (document.fonts?.ready) document.fonts.ready.then(placeIndicator).catch(() => {});
    syncTabs();
  }

  const sidebar = document.getElementById('homeSidebar');
  const sidebarToggle = document.getElementById('toggleSidebarBtn');
  const sidebarHide = document.getElementById('hideSidebarBtn');
  const syncSidebarState = () => {
    if (!sidebarToggle || !sidebar) return;
    const expanded = !document.getElementById('homeLayout')?.classList.contains('sidebar-collapsed')
      && !root.classList.contains('sidebar-init-collapsed');
    sidebarToggle.setAttribute('aria-expanded', String(expanded));
    sidebarToggle.setAttribute('aria-controls', 'homeSidebar');
    sidebarHide?.setAttribute('aria-controls', 'homeSidebar');
  };
  sidebarToggle?.addEventListener('click', () => requestAnimationFrame(syncSidebarState));
  sidebarHide?.addEventListener('click', () => requestAnimationFrame(syncSidebarState));
  syncSidebarState();

  const searchButton = document.getElementById('openSearchBtn');
  const searchModal = document.getElementById('searchModal');
  const syncSearchState = () => {
    if (!searchButton || !searchModal) return;
    const expanded = !searchModal.classList.contains('hidden');
    if (!expanded && searchModal.contains(document.activeElement)) searchButton.focus();
    searchButton.setAttribute('aria-expanded', String(expanded));
    searchModal.setAttribute('aria-hidden', String(!expanded));
  };
  if (searchModal) {
    const searchObserver = new MutationObserver(syncSearchState);
    searchObserver.observe(searchModal, { attributes: true, attributeFilter: ['class'] });
  }
  syncSearchState();

  const themeButton = document.getElementById('themeToggleBtn');
  const syncThemeState = () => themeButton?.setAttribute('aria-pressed', String(root.classList.contains('dark')));
  themeButton?.addEventListener('click', () => requestAnimationFrame(syncThemeState));
  syncThemeState();
})();
</script>"""

_HOME_CSS = r"""
body.journal-home-glass {
  isolation: isolate;
  background: var(--base) !important;
  color: var(--ink);
  font-family: var(--sans);
  line-height: 1.55;
}
body.journal-home-glass::before {
  content: "";
  position: fixed;
  z-index: -1;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(ellipse at 82% 2%, rgb(146 199 255 / .52), transparent 35%),
    radial-gradient(ellipse at 108% 43%, rgb(178 173 240 / .34), transparent 34%),
    radial-gradient(ellipse at 5% 90%, rgb(156 209 230 / .34), transparent 43%),
    linear-gradient(132deg, #f6f8fc, var(--base) 58%, #e8eff9);
}
:root.dark body.journal-home-glass::before,
:root[data-theme="dark"] body.journal-home-glass::before {
  background:
    radial-gradient(ellipse at 78% 3%, #25466e, transparent 42%),
    radial-gradient(ellipse at 105% 49%, #292e55, transparent 38%),
    radial-gradient(ellipse at 3% 93%, #173847, transparent 47%),
    var(--base);
}
body.journal-home-glass {
  --bg-page: var(--base);
  --bg-card: var(--sheet);
  --bg-elevated: var(--well);
  --bg-hover: rgb(117 170 228 / .12);
  --bg-active-row: rgb(22 134 251 / .12);
  --bg-header: var(--bar);
  --text-primary: var(--ink);
  --text-secondary: var(--soft);
  --text-muted: var(--muted);
  --border-subtle: var(--line);
  --border-strong: var(--edge);
  --color-accent: var(--blue);
  --shadow-card: var(--depth);
}
body.journal-home-glass > header {
  height: auto;
  min-height: calc(56px + env(safe-area-inset-top));
  padding-top: env(safe-area-inset-top);
  background: var(--sheen), var(--bar) !important;
  border-color: var(--bottom) !important;
  box-shadow: 0 4px 20px -13px rgb(42 72 116 / .34);
  -webkit-backdrop-filter: var(--filter);
  backdrop-filter: var(--filter);
}
body.journal-home-glass > header > div {
  max-width: 1280px;
  min-height: 55px;
}
body.journal-home-glass > header > div > a:first-child span:first-child {
  background: var(--bright);
  box-shadow: 0 0 0 4px rgb(31 139 255 / .12), inset 0 1px 1px #b3eaff;
}
body.journal-home-glass > header > div > a:first-child span:nth-child(2) {
  color: var(--ink);
  letter-spacing: -.035em;
}
body.journal-home-glass main {
  max-width: 1280px;
  padding-top: clamp(20px, 3.2vw, 38px);
  padding-bottom: calc(32px + env(safe-area-inset-bottom));
}
body.journal-home-glass footer > div { max-width: 1280px; }
body.journal-home-glass .text-secondary { color: var(--soft); }
body.journal-home-glass .text-muted { color: var(--muted); }
body.journal-home-glass .font-mono-num {
  font-family: "SFMono-Regular", ui-monospace, "JetBrains Mono", monospace;
  font-variant-numeric: tabular-nums;
}
body.journal-home-glass .surface-card {
  background: var(--sheen), var(--sheet);
  border: 1px solid var(--edge);
  border-bottom-color: var(--bottom);
  border-radius: 18px;
  box-shadow: var(--depth);
  -webkit-backdrop-filter: var(--filter);
  backdrop-filter: var(--filter);
}
body.journal-home-glass .journal-home-intro {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px 24px;
  padding: 0 0 21px;
  margin: 0 0 18px;
  border-bottom: 1px solid var(--line);
  animation: journalHomeRise .55s var(--ease) both;
}
body.journal-home-glass #journalHomeTitle {
  margin: 0;
  color: var(--ink);
  font-size: clamp(27px, 3.2vw, 38px);
  font-weight: 720;
  letter-spacing: -.05em;
  line-height: 1.2;
}
body.journal-home-glass .journal-home-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}
body.journal-home-glass .journal-home-handbook {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  min-height: 44px;
  padding: 8px 14px;
  border: 1px solid var(--edge);
  border-bottom-color: var(--bottom);
  border-radius: 15px;
  background: var(--sheen), var(--thumb);
  box-shadow: var(--depth);
  color: var(--blue);
  font-size: 13px;
  font-weight: 650;
  transition: transform .18s var(--ease), box-shadow .18s var(--ease), background .18s ease;
  -webkit-tap-highlight-color: transparent;
}
body.journal-home-glass .journal-home-handbook:hover {
  color: var(--blue);
  transform: translateY(-1px);
  box-shadow: inset 0 1px 1px rgb(255 255 255 / .55), 0 9px 22px -13px rgb(33 91 157 / .42);
}
body.journal-home-glass .journal-home-handbook:active { transform: scale(.98); }
body.journal-home-glass #homeLayout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(270px, 310px);
  align-items: start;
  gap: clamp(16px, 2.25vw, 28px);
  transition: grid-template-columns .36s var(--ease), gap .3s var(--ease);
}
body.journal-home-glass #mainStreamCol {
  width: auto;
  max-width: none;
  margin-inline: 0;
  min-width: 0;
  gap: 18px;
}
body.journal-home-glass #homeSidebar {
  display: block !important;
  width: auto;
  top: 76px;
  max-height: 1800px;
  overflow: hidden;
  opacity: 1;
  transform: translateX(0);
  visibility: visible;
  transition: max-height .36s var(--ease), opacity .24s ease, transform .3s var(--ease), visibility 0s;
}
body.journal-home-glass #homeLayout.sidebar-collapsed,
html.sidebar-init-collapsed body.journal-home-glass #homeLayout {
  grid-template-columns: minmax(0, 920px);
  justify-content: center;
}
body.journal-home-glass #homeLayout.sidebar-collapsed #homeSidebar,
html.sidebar-init-collapsed body.journal-home-glass #homeLayout #homeSidebar {
  display: block !important;
  max-height: 0;
  opacity: 0;
  transform: translateX(10px);
  visibility: hidden;
  pointer-events: none;
  transition: max-height .36s var(--ease), opacity .2s ease, transform .3s var(--ease), visibility 0s linear .36s;
}
body.journal-home-glass #homeLayout.sidebar-collapsed,
html.sidebar-init-collapsed body.journal-home-glass #homeLayout { row-gap: 0; }
body.journal-home-glass #homeLayout.sidebar-collapsed #mainStreamCol,
html.sidebar-init-collapsed body.journal-home-glass #homeLayout #mainStreamCol {
  max-width: none;
  margin-inline: 0;
}
body.journal-home-glass [class~="lg:hidden"].surface-card {
  background: var(--sheen), var(--sheet);
  border-color: var(--edge);
}
body.journal-home-glass #homeFilterTabs {
  position: relative;
  isolation: isolate;
  max-width: 100%;
  overflow-x: auto;
  scrollbar-width: none;
  border: 1px solid var(--edge);
  border-radius: 999px;
  background: var(--sheen), var(--well) !important;
  box-shadow: inset 0 1px 2px rgb(41 69 105 / .09);
  -webkit-overflow-scrolling: touch;
}
body.journal-home-glass #homeFilterTabs::-webkit-scrollbar { display: none; }
body.journal-home-glass .journal-home-segment-indicator {
  position: absolute;
  z-index: 0;
  top: 4px;
  left: 1px;
  width: var(--home-tab-width, 0px);
  height: var(--home-tab-height, 0px);
  border: 1px solid var(--edge);
  border-radius: 999px;
  background: var(--sheen), var(--thumb);
  box-shadow: inset 0 1px 1px var(--edge), 0 2px 7px -4px rgb(48 77 117 / .34);
  opacity: 0;
  pointer-events: none;
  transform: translate3d(var(--home-tab-x, 0px), var(--home-tab-y, 0px), 0);
  transition: transform .34s var(--ease), width .26s var(--ease), height .26s var(--ease), opacity .16s ease;
}
body.journal-home-glass .journal-home-segment-indicator.is-positioned { opacity: 1; }
body.journal-home-glass .filter-tab {
  position: relative;
  z-index: 1;
  min-height: 38px;
  padding: 7px 13px;
  border: 1px solid transparent;
  border-radius: 999px;
  color: var(--soft);
  font-size: 12px;
  font-weight: 560;
  transition: color .18s ease, background .2s var(--ease), box-shadow .2s var(--ease), transform .18s var(--ease);
}
body.journal-home-glass .filter-tab:hover { color: var(--ink); background: rgb(255 255 255 / .28); }
body.journal-home-glass .filter-tab:active { transform: scale(.97); }
body.journal-home-glass .filter-tab-active {
  background: transparent;
  border-color: transparent;
  color: var(--ink);
  box-shadow: none;
}
body.journal-home-glass #postStream {
  display: grid;
  gap: 9px;
  overflow: visible;
  padding: 0;
  background: transparent;
  border: 0;
  border-radius: 0;
  box-shadow: none;
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
}
body.journal-home-glass #postStream .stream-row {
  display: flex;
  align-items: center;
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid var(--edge);
  border-bottom-color: var(--bottom);
  border-radius: 16px;
  background: var(--sheen), var(--sheet);
  box-shadow: var(--depth);
  -webkit-backdrop-filter: var(--filter);
  backdrop-filter: var(--filter);
  transition: transform .19s var(--ease), background .18s ease, border-color .18s ease, box-shadow .19s ease;
  animation: journalHomeRise .38s var(--ease) backwards;
}
body.journal-home-glass #postStream .stream-row:nth-child(2) { animation-delay: 25ms; }
body.journal-home-glass #postStream .stream-row:nth-child(3) { animation-delay: 50ms; }
body.journal-home-glass #postStream .stream-row:nth-child(4) { animation-delay: 75ms; }
body.journal-home-glass #postStream .stream-row:nth-child(5) { animation-delay: 100ms; }
body.journal-home-glass #postStream .stream-row:last-child { border-bottom-color: var(--bottom); }
body.journal-home-glass #postStream .stream-row:hover {
  background: var(--sheen), var(--opened);
  border-color: var(--edge);
  box-shadow: inset 0 1px 1px var(--edge), 0 9px 20px -15px rgb(42 82 132 / .38);
  transform: translateY(-1px);
}
body.journal-home-glass #postStream .stream-row > div:first-child { flex: 1; min-width: 0; }
body.journal-home-glass #postStream .stream-row > div:last-child { min-width: max-content; }
body.journal-home-glass .tag-pill {
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--well);
  color: var(--soft);
  padding: 3px 9px;
  font-size: 10px;
}
body.journal-home-glass .tag-pill-review {
  border-color: rgb(22 134 251 / .28);
  background: rgb(22 134 251 / .10);
  color: var(--blue);
}
body.journal-home-glass .text-profit { color: #087b60; }
body.journal-home-glass .text-loss { color: #c13b51; }
:root.dark body.journal-home-glass .text-profit,
:root[data-theme="dark"] body.journal-home-glass .text-profit { color: #70d5b0; }
:root.dark body.journal-home-glass .text-loss,
:root[data-theme="dark"] body.journal-home-glass .text-loss { color: #ff9cae; }
body.journal-home-glass #homeSidebar > .surface-card { padding: 17px; }
body.journal-home-glass #homeMobileStats {
  display: none;
  overflow: hidden;
  border: 1px solid var(--edge);
  border-bottom-color: var(--bottom);
  border-radius: 16px;
  background: var(--sheen), var(--sheet);
  box-shadow: var(--depth);
  -webkit-backdrop-filter: var(--filter);
  backdrop-filter: var(--filter);
}
body.journal-home-glass #homeMobileStats > summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 44px;
  padding: 8px 14px;
  color: var(--soft);
  cursor: pointer;
  font-size: 12px;
  font-weight: 620;
  list-style: none;
  -webkit-tap-highlight-color: transparent;
}
body.journal-home-glass #homeMobileStats > summary::-webkit-details-marker { display: none; }
body.journal-home-glass #homeMobileStats > summary::after {
  content: "";
  width: 7px;
  height: 7px;
  margin: 0 3px 3px 10px;
  border: solid var(--muted);
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg);
  transition: transform .24s var(--ease);
}
body.journal-home-glass #homeMobileStats[open] > summary::after {
  margin-bottom: -3px;
  transform: rotate(225deg);
}
body.journal-home-glass #homeMobileStats[open] .journal-home-mobile-stats-panel {
  animation: journalHomeReveal .25s var(--ease) backwards;
}
body.journal-home-glass .journal-home-mobile-stats-panel { padding: 0 10px 10px; }
body.journal-home-glass .journal-home-mobile-stats-panel > .surface-card {
  padding: 10px 4px;
  border: 0;
  border-radius: 10px;
  background: transparent;
  box-shadow: none;
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
}
body.journal-home-glass #paginationBar { margin-top: 2px; }
body.journal-home-glass #paginationBar button,
body.journal-home-glass #toggleSidebarBtn,
body.journal-home-glass #hideSidebarBtn,
body.journal-home-glass #accountSelect,
body.journal-home-glass #periodSelect,
body.journal-home-glass #themeToggleBtn,
body.journal-home-glass #syncNowBtn,
body.journal-home-glass #openSearchBtn {
  border-color: var(--edge) !important;
  background: var(--sheen), var(--sheet) !important;
  color: var(--soft);
  box-shadow: inset 0 1px 1px rgb(255 255 255 / .38), 0 3px 10px -8px rgb(45 76 117 / .42);
  -webkit-backdrop-filter: var(--filter);
  backdrop-filter: var(--filter);
}
body.journal-home-glass #syncNowBtn,
body.journal-home-glass #themeToggleBtn {
  width: 44px;
  height: 44px;
  flex: none;
}
body.journal-home-glass #openSearchBtn {
  min-width: 44px;
  min-height: 44px;
  justify-content: center;
}
body.journal-home-glass #toggleSidebarBtn { min-height: 44px; }
body.journal-home-glass #hideSidebarBtn { width: 44px; height: 44px; }
body.journal-home-glass #paginationBar button:hover,
body.journal-home-glass #toggleSidebarBtn:hover,
body.journal-home-glass #themeToggleBtn:hover,
body.journal-home-glass #syncNowBtn:hover,
body.journal-home-glass #openSearchBtn:hover { color: var(--blue); }
body.journal-home-glass select { color: var(--ink) !important; }
body.journal-home-glass #searchModal {
  display: flex !important;
  visibility: hidden;
  opacity: 0;
  pointer-events: none;
  background: rgb(10 23 42 / .38) !important;
  -webkit-backdrop-filter: blur(12px) saturate(125%);
  backdrop-filter: blur(12px) saturate(125%);
  transition: opacity .22s ease, visibility 0s linear .22s;
}
body.journal-home-glass #searchModal.flex {
  visibility: visible;
  opacity: 1;
  pointer-events: auto;
  transition: opacity .22s ease, visibility 0s;
}
body.journal-home-glass #searchModal > div {
  background: var(--sheen), var(--opened);
  border-color: var(--edge);
  border-radius: 20px;
  box-shadow: 0 18px 60px -26px rgb(2 20 43 / .55), var(--depth);
  -webkit-backdrop-filter: var(--filter);
  backdrop-filter: var(--filter);
  opacity: 0;
  transform: translateY(10px) scale(.985);
  transition: opacity .22s ease, transform .32s var(--ease);
}
body.journal-home-glass #searchModal.flex > div {
  opacity: 1;
  transform: translateY(0) scale(1);
}
body.journal-home-glass #searchInput { color: var(--ink); }
body.journal-home-glass #searchResults > a { color: var(--ink); }
body.journal-home-glass :focus-visible { outline: 2px solid var(--bright); outline-offset: 2px; }
body.journal-home-glass a,
body.journal-home-glass button { -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
body.journal-home-glass footer {
  border-color: var(--line) !important;
  color: var(--muted);
}
@keyframes journalHomeRise {
  from { opacity: 0; transform: translateY(7px); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes journalHomeReveal {
  from { opacity: 0; transform: translateY(-4px); }
  to { opacity: 1; transform: translateY(0); }
}
@media (min-width: 1024px) {
  body.journal-home-glass #homeSidebar { display: block !important; }
}
@media (max-width: 1023px) {
  body.journal-home-glass #homeLayout { grid-template-columns: minmax(0, 1fr); }
  body.journal-home-glass #homeLayout #homeSidebar { display: none !important; }
  body.journal-home-glass #homeMobileStats { display: block; }
  body.journal-home-glass #homeLayout.sidebar-collapsed,
  html.sidebar-init-collapsed body.journal-home-glass #homeLayout { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 640px) {
  body.journal-home-glass > header > div { padding-inline: 13px; gap: 6px; }
  body.journal-home-glass > header > div > div { gap: 4px; }
  body.journal-home-glass #mainStreamCol { gap: 15px; }
  body.journal-home-glass .journal-home-intro {
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    padding-bottom: 15px;
    margin-bottom: 14px;
  }
  body.journal-home-glass .journal-home-actions { justify-content: flex-start; gap: 6px; }
  body.journal-home-glass .journal-home-handbook { min-height: 40px; padding-inline: 11px; font-size: 12.5px; }
  body.journal-home-glass #mainStreamCol > div.flex.items-center.justify-between.gap-3.flex-wrap { gap: 10px; }
  body.journal-home-glass #homeFilterTabs { width: 100%; }
  body.journal-home-glass #homeFilterTabs .filter-tab { flex: none; padding-inline: 11px; }
  body.journal-home-glass #mainStreamCol > div.flex.items-center.justify-between.gap-3.flex-wrap > div:last-child {
    width: 100%;
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
  body.journal-home-glass #accountSelect,
  body.journal-home-glass #periodSelect { max-width: 100%; }
  body.journal-home-glass #postStream .stream-row {
    align-items: flex-start;
    gap: 12px;
    padding: 13px 13px;
    border-radius: 15px;
  }
  body.journal-home-glass #postStream .stream-row > div:last-child { align-self: flex-end; }
  body.journal-home-glass #searchModal { padding-top: max(20px, env(safe-area-inset-top)); }
  body.journal-home-glass #searchModal > div { padding: 14px; }
  body.journal-home-glass #openSearchBtn kbd { display: none; }
  body.journal-home-glass footer > div { padding-bottom: env(safe-area-inset-bottom); }
}
@media (max-width: 375px) {
  body.journal-home-glass > header > div > a:first-child { gap: 7px; }
  body.journal-home-glass > header > div > a:first-child span:nth-child(2) { font-size: 13px; }
  body.journal-home-glass #postStream .stream-row > div:last-child { min-width: auto; }
}
@media (prefers-reduced-motion: reduce) {
  body.journal-home-glass *, body.journal-home-glass *::before, body.journal-home-glass *::after {
    scroll-behavior: auto !important;
    animation-duration: 0s !important;
    transition-duration: 0s !important;
  }
}
@media (prefers-reduced-transparency: reduce), (prefers-contrast: more) {
  body.journal-home-glass .surface-card,
  body.journal-home-glass #postStream .stream-row,
  body.journal-home-glass .journal-home-handbook,
  body.journal-home-glass #homeFilterTabs,
  body.journal-home-glass #searchModal > div {
    background: var(--solid) !important;
    -webkit-backdrop-filter: none;
    backdrop-filter: none;
    border-color: var(--muted);
  }
}
@supports not ((backdrop-filter: blur(2px)) or (-webkit-backdrop-filter: blur(2px))) {
  body.journal-home-glass .surface-card,
  body.journal-home-glass #postStream .stream-row,
  body.journal-home-glass .journal-home-handbook,
  body.journal-home-glass #homeFilterTabs { background: var(--solid); }
}
"""


def _with_missing_attributes(tag: str, attributes: dict[str, str]) -> str:
    for name, value in attributes.items():
        if re.search(rf"\b{re.escape(name)}\s*=", tag):
            continue
        tag = tag[:-1] + f' {name}="{value}">'
    return tag


def _wrap_mobile_stats(document: str) -> str:
    """Put the existing mobile summary inside a closed native disclosure."""
    if 'id="homeMobileStats"' in document:
        return document
    stats_open = re.search(
        r'<div\b(?=[^>]*class="(?=[^"]*\blg:hidden\b)(?=[^"]*\bsurface-card\b)[^"]*")[^>]*>',
        document,
    )
    if not stats_open:
        return document

    depth = 1
    stats_end = None
    for token in re.compile(r'</?div\b[^>]*>').finditer(document, stats_open.end()):
        if token.group(0).startswith('</'):
            depth -= 1
        else:
            depth += 1
        if depth == 0:
            stats_end = token.end()
            break
    if stats_end is None:
        raise ValueError("Unclosed mobile statistics element")

    block = document[stats_open.start():stats_end]
    opening = stats_open.group(0)
    class_match = re.search(r'\bclass="([^"]*)"', opening)
    if class_match:
        classes = " ".join(name for name in class_match.group(1).split() if name != "lg:hidden")
        opening = opening[:class_match.start()] + f'class="{classes}"' + opening[class_match.end():]
        block = opening + block[len(stats_open.group(0)):]

    disclosure = (
        '<details id="homeMobileStats" class="journal-home-mobile-stats">\n'
        '  <summary aria-controls="homeMobileStatsContent">历史交易统计</summary>\n'
        '  <div id="homeMobileStatsContent" class="journal-home-mobile-stats-panel">\n'
        f'    {block}\n'
        '  </div>\n'
        '</details>'
    )
    return document[:stats_open.start()] + disclosure + document[stats_end:]


def render_home_design(document: str, *, glass_tokens: str | None = None) -> str:
    """Apply the home-only glass design to a generated home HTML document.

    This function does not access the network, mutate its input, or call any
    journal synchronization code. Repeated calls replace their own marked
    style and script blocks and do not duplicate the introduction.
    """
    if 'id="homeLayout"' not in document or 'id="postStream"' not in document:
        raise ValueError("Expected a generated Spike Journal home page")
    if "</head>" not in document or "</body>" not in document:
        raise ValueError("Expected a complete HTML document")

    document = document.replace("searchData = d; renderResults('');", "searchData = d; renderResults(input.value);", 1)
    tokens = glass_tokens if glass_tokens is not None else _GLASS_TOKENS.read_text(encoding="utf-8")
    style_contents = tokens.rstrip() + "\n" + _HOME_CSS
    style = f'<style id="{_STYLE_ID}">\n{style_contents}\n</style>'
    style_pattern = re.compile(rf'<style id="{re.escape(_STYLE_ID)}">.*?</style>', re.DOTALL)
    if style_pattern.search(document):
        document = style_pattern.sub(lambda _: style, document, count=1)
    else:
        document = document.replace("</head>", style + "\n</head>", 1)

    document = re.sub(
        r'(<meta\s+name="viewport"\s+content=")([^"]*)(")',
        lambda m: m.group(1) + (m.group(2) if "viewport-fit=" in m.group(2) else m.group(2) + ", viewport-fit=cover") + m.group(3),
        document,
        count=1,
    )

    body_match = re.search(r"<body\b[^>]*>", document)
    if not body_match:
        raise ValueError("Expected a body element")
    body_tag = body_match.group(0)
    if re.search(r'\bclass="[^"]*\bjournal-home-glass\b', body_tag):
        pass
    elif re.search(r'\bclass="[^"]*"', body_tag):
        body_tag = re.sub(
            r'\bclass="([^"]*)"',
            lambda m: f'class="{m.group(1)} journal-home-glass"',
            body_tag,
            count=1,
        )
    else:
        body_tag = body_tag[:-1] + ' class="journal-home-glass">'
    document = document[:body_match.start()] + body_tag + document[body_match.end():]

    # Move the timeline link out of the cramped mobile action bar into the
    # introduction, where its full, explicit name remains easy to reach.
    header_match = re.search(r"<header\b[^>]*>.*?</header>", document, re.DOTALL)
    if header_match:
        header = re.sub(
            r'<a\b(?=[^>]*\bhref="/timeline/")[^>]*>.*?</a>',
            "",
            header_match.group(0),
            count=1,
            flags=re.DOTALL,
        )
        document = document[:header_match.start()] + header + document[header_match.end():]

    intro_pattern = re.compile(r'<section id="journalHomeIntro"(?=[\s>]).*?</section>', re.DOTALL)
    if intro_pattern.search(document):
        document = intro_pattern.sub(lambda _: _HOME_INTRO, document, count=1)
    else:
        stream_col = re.search(r'<div\b(?=[^>]*\bid="mainStreamCol")[^>]*>', document)
        if not stream_col:
            raise ValueError("Expected the home article stream column")
        document = document[:stream_col.end()] + "\n    " + _HOME_INTRO + document[stream_col.end():]

    document = _wrap_mobile_stats(document)

    # Preserve the existing filter buttons and behavior; these attributes make
    # their pressed state explicit to assistive technology.
    filter_open = re.search(
        r'<div\b(?=[^>]*class="[^"]*\bgap-1\b[^"]*\bp-1\b[^"]*")[^>]*>',
        document,
    )
    if filter_open:
        tag = filter_open.group(0)
        if 'id="homeFilterTabs"' not in tag:
            tag = tag[:-1] + ' id="homeFilterTabs" role="group" aria-label="按类型筛选文章">'
        document = document[:filter_open.start()] + tag + document[filter_open.end():]

    def add_filter_semantics(match: re.Match[str]) -> str:
        tag = match.group(0)
        pressed = "true" if "filter-tab-active" in tag else "false"
        return _with_missing_attributes(tag, {"aria-pressed": pressed})

    if 'id="homeFilterTabs"' in document:
        document = re.sub(r'<button\b(?=[^>]*\bdata-filter=)[^>]*>', add_filter_semantics, document)

    def add_id_attributes(element_id: str, attributes: dict[str, str], html_document: str) -> str:
        pattern = re.compile(rf'<(?:button|input|div)\b(?=[^>]*\bid="{re.escape(element_id)}")[^>]*>')
        return pattern.sub(lambda match: _with_missing_attributes(match.group(0), attributes), html_document, count=1)

    document = add_id_attributes("openSearchBtn", {
        "aria-label": "搜索历史手记",
        "aria-controls": "searchModal",
        "aria-expanded": "false",
        "aria-keyshortcuts": "Meta+K Control+K",
    }, document)
    document = add_id_attributes("searchModal", {
        "role": "dialog",
        "aria-modal": "true",
        "aria-label": "搜索历史手记",
        "aria-hidden": "true",
    }, document)
    document = add_id_attributes("searchInput", {"aria-label": "搜索历史手记"}, document)
    document = add_id_attributes("closeSearchBtn", {"aria-label": "关闭搜索"}, document)
    document = add_id_attributes("toggleSidebarBtn", {
        "aria-expanded": "false",
        "aria-controls": "homeSidebar",
    }, document)
    document = add_id_attributes("hideSidebarBtn", {"aria-controls": "homeSidebar"}, document)
    document = add_id_attributes("themeToggleBtn", {"aria-pressed": "false"}, document)

    script_pattern = re.compile(rf'<script id="{re.escape(_SCRIPT_ID)}">.*?</script>', re.DOTALL)
    if script_pattern.search(document):
        document = script_pattern.sub(lambda _: _HOME_SCRIPT, document, count=1)
    else:
        document = document.replace("</body>", _HOME_SCRIPT + "\n</body>", 1)
    return document


def write_home_preview(source_path: Path, output_path: Path) -> Path:
    """Render a separate preview file; never overwrite the cached source."""
    source_path = source_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    if source_path == output_path:
        raise ValueError("Preview output must differ from the source dist file")
    rendered = render_home_design(source_path.read_text(encoding="utf-8"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered, encoding="utf-8")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a safe Spike Journal home-only preview from cached dist HTML.")
    parser.add_argument("--source", type=Path, required=True, help="Existing dist/index.html")
    parser.add_argument("--output", type=Path, required=True, help="Separate output HTML path; may not equal --source")
    args = parser.parse_args()
    print(write_home_preview(args.source, args.output))


if __name__ == "__main__":
    main()
