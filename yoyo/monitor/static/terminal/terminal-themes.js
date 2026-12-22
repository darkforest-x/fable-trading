/* 1:1 Web port of SpikeDesktop Theme.swift + IndicatorSettings.swift.
 * 6 curated presets (default tvClassic: obsidian chrome + pure white canvas),
 * 5 primary accents, 3 glass modes + Solid-Canvas Guard, and full indicator settings. */
(() => {
  'use strict';

  const STORAGE_KEYS = {
    theme: 'spike.web.terminal.theme.v1',
    accent: 'spike.web.terminal.accent.v1',
    glass: 'spike.web.terminal.glass.v1',
    solidGuard: 'spike.web.terminal.solidCanvasGuard.v1',
    overlay: 'spike.web.terminal.overlay.v1',
    indicatorSettings: 'spike.web.terminal.indicatorSettings.v1',
    candleStyle: 'spike.web.terminal.candleStyle.v1',
    fibSettings: 'spike.web.terminal.fibSettings.v1',
  };

  function hexAlpha(hex, alpha = 1) {
    const clean = String(hex || '#000000').replace('#', '');
    const full = clean.length === 3 ? clean.split('').map(c => c + c).join('') : clean;
    const n = parseInt(full, 16);
    if (!Number.isFinite(n)) return `rgba(0,0,0,${alpha})`;
    const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    return alpha >= 0.999 ? `rgb(${r},${g},${b})` : `rgba(${r},${g},${b},${Number(alpha).toFixed(3)})`;
  }

  const THEME_PRESETS = [
    { id: 'tvClassic', label: 'TV 经典', darkChrome: true, darkCanvas: false, previewChrome: '#0E0F13', previewCanvas: '#FFFFFF', previewDot: null },
    { id: 'midnightSlate', label: '午夜海蓝', darkChrome: true, darkCanvas: true, previewChrome: '#1B1F2B', previewCanvas: '#131722', previewDot: null },
    { id: 'dark', label: '纯黑 OLED', darkChrome: true, darkCanvas: true, previewChrome: '#0D0E12', previewCanvas: '#060709', previewDot: null },
    { id: 'warmPaper', label: '暖纸浅色', darkChrome: false, darkCanvas: false, previewChrome: '#EFECE5', previewCanvas: '#F7F5F0', previewDot: null },
    { id: 'graphiteAmber', label: '彭博炭灰', darkChrome: true, darkCanvas: true, previewChrome: '#1C1D20', previewCanvas: '#141517', previewDot: '#F59E0B' },
    { id: 'light', label: '全浅色', darkChrome: false, darkCanvas: false, previewChrome: '#EAEDF3', previewCanvas: '#FFFFFF', previewDot: null },
  ];

  const ACCENT_PRESETS = [
    { id: 'tvBlue', label: '经典蓝', dark: '#2962FF', light: '#2962FF', swatch: '#2962FF' },
    { id: 'emerald', label: '翡翠绿', dark: '#10B981', light: '#059669', swatch: '#10B981' },
    { id: 'amber', label: '琥珀金', dark: '#F59E0B', light: '#D97706', swatch: '#F59E0B' },
    { id: 'indigo', label: '靛紫', dark: '#7C3AED', light: '#6D28D9', swatch: '#7C3AED' },
    { id: 'slate', label: '极简石墨', dark: '#94A3B8', light: '#475569', swatch: '#94A3B8' },
  ];

  const GLASS_MODES = [
    { id: 'solid', label: '纯色模式' },
    { id: 'subtle', label: '轻度磨砂' },
    { id: 'liquid', label: '通透玻璃' },
  ];

  const PALETTES = {
    tvClassic: {
      id: 'tvClassic', darkChrome: true, darkCanvas: false,
      gutterBg: '#000000', titlebarBg: '#000000', tabActiveBg: '#1A1C22',
      chromeBg: '#0E0F13', sidebarBg: '#0E0F13', canvasBg: '#FFFFFF',
      hairline: '#22242C', canvasHairline: '#E6E9F0', gridLine: '#F3F5F9',
      textPrimary: '#D1D4DC', textSecondary: '#868993', textMuted: '#5D606B',
      canvasTextPrimary: '#131722', canvasTextSecondary: '#5D606B', canvasTextMuted: '#787B86',
      crosshairBadgeBg: '#131722', crosshairBadgeFg: '#FFFFFF',
      accent: '#2962FF', accentSoft: 'rgba(41,98,255,0.20)',
      controlActiveBg: '#24262E', controlActiveFg: '#FFFFFF',
      solidActiveBg: '#FFFFFF', solidActiveFg: '#09090B',
      rowSelectedBg: '#1A1C23', rowHoverBg: '#15171C',
      bull: '#22AB94', bullSoft: 'rgba(34,171,148,0.18)',
      bear: '#F23645', bearSoft: 'rgba(242,54,69,0.18)',
      candleBull: '#4CAF50', candleBear: '#E53935', warn: '#F59E0B',
      month1618: 'rgba(201,50,72,0.78)', monthBoundary: 'rgba(142,148,160,0.72)',
      monday1618Upper: '#C93248', monday1618Lower: '#087F69', mondayRange: '#9399A2',
      midpointLine: '#787B86', innerFibUpper: '#408DDD', innerFibLower: '#8A6CBD',
      cloudBull: 'rgba(55,169,137,0.20)', cloudBear: 'rgba(209,106,129,0.18)',
      trendlineColor: '#2B2F36',
      v19CandleOrdinary: '#8B9099', v19CandleMonday: '#30D158', v19CandleKey: '#0A84FF',
      v19ProfitFill: 'rgba(16,185,129,0.23)', v19LossFill: 'rgba(244,63,94,0.27)',
      v19RInk: '#009B6B', v19FibLine: '#17191D', v19ExtremaLine: '#9399A2',
    },
    midnightSlate: {
      id: 'midnightSlate', darkChrome: true, darkCanvas: true,
      gutterBg: '#0B0E14', titlebarBg: '#0B0E14', tabActiveBg: '#252B3B',
      chromeBg: '#171B26', sidebarBg: '#171B26', canvasBg: '#131722',
      hairline: '#2A3042', canvasHairline: '#23293A', gridLine: '#1C2130',
      textPrimary: '#E2E8F0', textSecondary: '#94A3B8', textMuted: '#64748B',
      canvasTextPrimary: '#E2E8F0', canvasTextSecondary: '#9AA5B8', canvasTextMuted: '#677286',
      crosshairBadgeBg: '#363C4E', crosshairBadgeFg: '#F8FAFC',
      accent: '#2962FF', accentSoft: 'rgba(41,98,255,0.20)',
      controlActiveBg: '#2A3142', controlActiveFg: '#FFFFFF',
      solidActiveBg: '#F1F5F9', solidActiveFg: '#0B0E14',
      rowSelectedBg: '#202636', rowHoverBg: '#1C2230',
      bull: '#10B981', bullSoft: 'rgba(16,185,129,0.18)',
      bear: '#EF4444', bearSoft: 'rgba(239,68,68,0.18)',
      candleBull: '#26A69A', candleBear: '#EF5350', warn: '#F59E0B',
      month1618: 'rgba(224,90,102,0.80)', monthBoundary: 'rgba(122,133,153,0.65)',
      monday1618Upper: '#F23645', monday1618Lower: '#10B981', mondayRange: '#94A3B8',
      midpointLine: '#8E97A8', innerFibUpper: '#60A5FA', innerFibLower: '#A78BFA',
      cloudBull: 'rgba(45,184,143,0.24)', cloudBear: 'rgba(210,100,124,0.23)',
      trendlineColor: '#7DD3FC',
      v19CandleOrdinary: '#94A3B8', v19CandleMonday: '#34D399', v19CandleKey: '#38BDF8',
      v19ProfitFill: 'rgba(16,185,129,0.26)', v19LossFill: 'rgba(244,63,94,0.28)',
      v19RInk: '#34D399', v19FibLine: '#CBD5E1', v19ExtremaLine: '#94A3B8',
    },
    dark: {
      id: 'dark', darkChrome: true, darkCanvas: true,
      gutterBg: '#000000', titlebarBg: '#000000', tabActiveBg: '#1A1C22',
      chromeBg: '#0D0E12', sidebarBg: '#0D0E12', canvasBg: '#060709',
      hairline: '#22242C', canvasHairline: '#1B1E26', gridLine: '#12141B',
      textPrimary: '#D1D4DC', textSecondary: '#868993', textMuted: '#5D606B',
      canvasTextPrimary: '#D1D4DC', canvasTextSecondary: '#9598A1', canvasTextMuted: '#626672',
      crosshairBadgeBg: '#2A2E39', crosshairBadgeFg: '#F0F3FA',
      accent: '#2962FF', accentSoft: 'rgba(41,98,255,0.18)',
      controlActiveBg: '#22242C', controlActiveFg: '#FFFFFF',
      solidActiveBg: '#FFFFFF', solidActiveFg: '#000000',
      rowSelectedBg: '#181A22', rowHoverBg: '#14161C',
      bull: '#22AB94', bullSoft: 'rgba(34,171,148,0.18)',
      bear: '#F23645', bearSoft: 'rgba(242,54,69,0.18)',
      candleBull: '#4CAF50', candleBear: '#E53935', warn: '#F59E0B',
      month1618: 'rgba(201,75,83,0.78)', monthBoundary: 'rgba(106,112,126,0.65)',
      monday1618Upper: '#F23645', monday1618Lower: '#089981', mondayRange: '#9399A2',
      midpointLine: '#8E929B', innerFibUpper: '#60A5FA', innerFibLower: '#A78BFA',
      cloudBull: 'rgba(45,184,143,0.24)', cloudBear: 'rgba(210,100,124,0.23)',
      trendlineColor: '#92DCE5',
      v19CandleOrdinary: '#8B9099', v19CandleMonday: '#30D158', v19CandleKey: '#0A84FF',
      v19ProfitFill: 'rgba(16,185,129,0.28)', v19LossFill: 'rgba(244,63,94,0.30)',
      v19RInk: '#23E6AD', v19FibLine: '#D1D4DC', v19ExtremaLine: '#9399A2',
    },
    warmPaper: {
      id: 'warmPaper', darkChrome: false, darkCanvas: false,
      gutterBg: '#E6E2D8', titlebarBg: '#EBE7DE', tabActiveBg: '#FBF9F5',
      chromeBg: '#F3F0E9', sidebarBg: '#F3F0E9', canvasBg: '#F7F5F0',
      hairline: '#DDD8CC', canvasHairline: '#E3DEC4', gridLine: '#ECE8DE',
      textPrimary: '#1F2328', textSecondary: '#57534E', textMuted: '#78716C',
      canvasTextPrimary: '#1C1917', canvasTextSecondary: '#57534E', canvasTextMuted: '#78716C',
      crosshairBadgeBg: '#292524', crosshairBadgeFg: '#FAF9F6',
      accent: '#2962FF', accentSoft: 'rgba(41,98,255,0.12)',
      controlActiveBg: '#E5E0D5', controlActiveFg: '#1C1917',
      solidActiveBg: '#1C1917', solidActiveFg: '#FAF9F6',
      rowSelectedBg: '#E9E4D9', rowHoverBg: '#EFECE3',
      bull: '#0F766E', bullSoft: 'rgba(15,118,110,0.12)',
      bear: '#DC2626', bearSoft: 'rgba(220,38,38,0.12)',
      candleBull: '#2E7D32', candleBear: '#C62828', warn: '#B45309',
      month1618: 'rgba(190,18,60,0.78)', monthBoundary: 'rgba(138,131,120,0.72)',
      monday1618Upper: '#BE123C', monday1618Lower: '#0F766E', mondayRange: '#8A8378',
      midpointLine: '#78716C', innerFibUpper: '#2563EB', innerFibLower: '#7C3AED',
      cloudBull: 'rgba(15,118,110,0.17)', cloudBear: 'rgba(190,18,60,0.15)',
      trendlineColor: '#292524',
      v19CandleOrdinary: '#8C857B', v19CandleMonday: '#16A34A', v19CandleKey: '#0284C7',
      v19ProfitFill: 'rgba(5,150,105,0.20)', v19LossFill: 'rgba(225,29,72,0.22)',
      v19RInk: '#047857', v19FibLine: '#292524', v19ExtremaLine: '#8A8378',
    },
    graphiteAmber: {
      id: 'graphiteAmber', darkChrome: true, darkCanvas: true,
      gutterBg: '#0C0C0E', titlebarBg: '#0C0C0E', tabActiveBg: '#27282D',
      chromeBg: '#1B1C20', sidebarBg: '#1B1C20', canvasBg: '#141517',
      hairline: '#2E2F34', canvasHairline: '#25262B', gridLine: '#1C1D21',
      textPrimary: '#E7E5E4', textSecondary: '#A8A29E', textMuted: '#78716C',
      canvasTextPrimary: '#E7E5E4', canvasTextSecondary: '#A8A29E', canvasTextMuted: '#78716C',
      crosshairBadgeBg: '#33343A', crosshairBadgeFg: '#FAFAF9',
      accent: '#F59E0B', accentSoft: 'rgba(245,158,11,0.20)',
      controlActiveBg: '#2B2C31', controlActiveFg: '#FFFFFF',
      solidActiveBg: '#F59E0B', solidActiveFg: '#111113',
      rowSelectedBg: '#24252A', rowHoverBg: '#202126',
      bull: '#22C55E', bullSoft: 'rgba(34,197,94,0.18)',
      bear: '#EF4444', bearSoft: 'rgba(239,68,68,0.18)',
      candleBull: '#22C55E', candleBear: '#EF4444', warn: '#FBBF24',
      month1618: 'rgba(245,158,11,0.80)', monthBoundary: 'rgba(120,113,108,0.70)',
      monday1618Upper: '#F87171', monday1618Lower: '#34D399', mondayRange: '#A8A29E',
      midpointLine: '#9C9690', innerFibUpper: '#FBBF24', innerFibLower: '#FB923C',
      cloudBull: 'rgba(34,197,94,0.20)', cloudBear: 'rgba(239,68,68,0.20)',
      trendlineColor: '#FCD34D',
      v19CandleOrdinary: '#9CA3AF', v19CandleMonday: '#4ADE80', v19CandleKey: '#FBBF24',
      v19ProfitFill: 'rgba(34,197,94,0.24)', v19LossFill: 'rgba(239,68,68,0.26)',
      v19RInk: '#4ADE80', v19FibLine: '#D6D3D1', v19ExtremaLine: '#A8A29E',
    },
    light: {
      id: 'light', darkChrome: false, darkCanvas: false,
      gutterBg: '#E2E6EE', titlebarBg: '#EAEDF3', tabActiveBg: '#FFFFFF',
      chromeBg: '#FFFFFF', sidebarBg: '#FFFFFF', canvasBg: '#FFFFFF',
      hairline: '#E2E6EE', canvasHairline: '#E6E9F0', gridLine: '#F3F5F9',
      textPrimary: '#131722', textSecondary: '#50535E', textMuted: '#787B86',
      canvasTextPrimary: '#131722', canvasTextSecondary: '#5D606B', canvasTextMuted: '#787B86',
      crosshairBadgeBg: '#131722', crosshairBadgeFg: '#FFFFFF',
      accent: '#2962FF', accentSoft: '#EBF4FF',
      controlActiveBg: '#E8ECF2', controlActiveFg: '#131722',
      solidActiveBg: '#131722', solidActiveFg: '#FFFFFF',
      rowSelectedBg: '#EFF2F7', rowHoverBg: '#F5F7FA',
      bull: '#089981', bullSoft: '#ECFDF5',
      bear: '#F23645', bearSoft: '#FFF1F2',
      candleBull: '#4CAF50', candleBear: '#E53935', warn: '#D97706',
      month1618: 'rgba(201,50,72,0.78)', monthBoundary: 'rgba(142,148,160,0.72)',
      monday1618Upper: '#C93248', monday1618Lower: '#087F69', mondayRange: '#9399A2',
      midpointLine: '#787B86', innerFibUpper: '#408DDD', innerFibLower: '#8A6CBD',
      cloudBull: 'rgba(55,169,137,0.20)', cloudBear: 'rgba(209,106,129,0.18)',
      trendlineColor: '#2B2F36',
      v19CandleOrdinary: '#8B9099', v19CandleMonday: '#30D158', v19CandleKey: '#0A84FF',
      v19ProfitFill: 'rgba(16,185,129,0.23)', v19LossFill: 'rgba(244,63,94,0.27)',
      v19RInk: '#009B6B', v19FibLine: '#17191D', v19ExtremaLine: '#9399A2',
    },
  };

  function resolvePalette(themeMode = 'tvClassic', accentId = 'tvBlue') {
    let key = themeMode;
    if (key === 'system') {
      const prefersDark = typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      key = prefersDark ? 'midnightSlate' : 'light';
    }
    const base = PALETTES[key] || PALETTES.tvClassic;
    const accentSpec = ACCENT_PRESETS.find(a => a.id === accentId) || ACCENT_PRESETS[0];
    if (accentSpec.id === 'tvBlue') return { ...base };
    const accent = base.darkChrome ? accentSpec.dark : accentSpec.light;
    const accentSoft = hexAlpha(accent, base.darkChrome ? 0.20 : 0.13);
    return { ...base, accent, accentSoft };
  }

  function applyPaletteToElement(el, palette, glassMode = 'solid', solidCanvasGuard = true) {
    if (!el || !palette) return;
    const s = el.style;
    const isTranslucent = glassMode === 'subtle' || glassMode === 'liquid';
    const chromeAlpha = glassMode === 'liquid' ? (palette.darkChrome ? 0.72 : 0.78)
      : glassMode === 'subtle' ? (palette.darkChrome ? 0.86 : 0.90) : 1.0;
    const canvasAlpha = (isTranslucent && !solidCanvasGuard)
      ? (glassMode === 'liquid' ? (palette.darkCanvas ? 0.82 : 0.86) : (palette.darkCanvas ? 0.92 : 0.94))
      : 1.0;

    s.setProperty('--st-gutter', palette.gutterBg);
    s.setProperty('--st-titlebar', palette.titlebarBg);
    s.setProperty('--st-tab-active', palette.tabActiveBg);
    s.setProperty('--st-chrome', chromeAlpha < 1 ? hexAlpha(palette.chromeBg, chromeAlpha) : palette.chromeBg);
    s.setProperty('--st-chrome-solid', palette.chromeBg);
    s.setProperty('--st-sidebar', chromeAlpha < 1 ? hexAlpha(palette.sidebarBg, chromeAlpha) : palette.sidebarBg);
    s.setProperty('--st-canvas', canvasAlpha < 1 ? hexAlpha(palette.canvasBg, canvasAlpha) : palette.canvasBg);
    s.setProperty('--st-hairline', palette.hairline);
    s.setProperty('--st-canvas-hairline', palette.canvasHairline);
    s.setProperty('--st-text', palette.textPrimary);
    s.setProperty('--st-text-2', palette.textSecondary);
    s.setProperty('--st-text-muted', palette.textMuted);
    s.setProperty('--st-canvas-text', palette.canvasTextPrimary);
    s.setProperty('--st-canvas-text-2', palette.canvasTextSecondary);
    s.setProperty('--st-canvas-text-muted', palette.canvasTextMuted);
    s.setProperty('--st-accent', palette.accent);
    s.setProperty('--st-accent-soft', palette.accentSoft);
    s.setProperty('--st-ctrl-active-bg', palette.controlActiveBg);
    s.setProperty('--st-ctrl-active-fg', palette.controlActiveFg);
    s.setProperty('--st-solid-active-bg', palette.solidActiveBg);
    s.setProperty('--st-solid-active-fg', palette.solidActiveFg);
    s.setProperty('--st-row-sel', palette.rowSelectedBg);
    s.setProperty('--st-row-hover', palette.rowHoverBg);
    s.setProperty('--st-bull', palette.bull);
    s.setProperty('--st-bull-soft', palette.bullSoft);
    s.setProperty('--st-bear', palette.bear);
    s.setProperty('--st-bear-soft', palette.bearSoft);
    s.setProperty('--st-warn', palette.warn);
    s.setProperty('--st-blur', glassMode === 'liquid' ? '22px' : glassMode === 'subtle' ? '12px' : '0px');
    el.dataset.darkChrome = String(Boolean(palette.darkChrome));
    el.dataset.darkCanvas = String(Boolean(palette.darkCanvas));
    el.dataset.glass = glassMode;
    el.dataset.themePreset = palette.id;
  }

  const DEFAULT_OVERLAY_CONFIG = Object.freeze({
    showGrid: false,
    showMonthFib: true,
    showMondayFib: true,
    showInternalFib: false,
    showCloud: true,
    showV19Plans: true,
    showV19Markers: true,
    showV19KeyCandles: false,
    useV19CandlePalette: true,
    showAverages: false,
    showOrderSignalV3: false,
    showTrendline: true,
    showVolume: false,
    showPaperTrades: false,
    showDrawings: true,
    hollowBullCandles: false,
    indicatorsExpanded: true,
  });

  const DEFAULT_INDICATOR_SETTINGS = Object.freeze({
    cloudV19: {
      planTimeframe: '12H',
      lock12HCloudDirection: true,
      btcEthStopPct: 1.5,
      otherStopPct: 3.0,
      markerBoundary: 'mondayBounds',
      tlShowSupport: false,
      tlLeftGuide: true,
      tlSwing: 3,
      tlMinSpan: 72,
      tlGap: 24,
      tlNearAtr: 0.65,
      tlMaxGap: 5.0,
      cloudBullHex: '#2DB88F',
      cloudBearHex: '#D2647C',
      cloudOpacity: 0.22,
      profitFillHex: '#10B981',
      lossFillHex: '#F43F5E',
      planOpacity: 0.26,
      distinguishPreConfirmZone: false,
      showRLabels: false,
      mondayCandleHex: '#30D158',
      ordinaryCandleHex: '#8B9099',
      tlResistanceDarkHex: '#92DCE5',
      tlResistanceLightHex: '#2B2F36',
      tlSupportHex: '#EAAE67',
      tlLineWidth: 1.05,
      tlHistoryOpacity: 0.34,
      mondayLineWidth: 1.0,
    },
    monthFib: {
      timezoneId: 'America/New_York',
      upper1618Hex: '#C94B53',
      lower1618Hex: '#C94B53',
      boundaryHex: '#6A707E',
      showFirstWeekBounds: false,
      lineWidth: 1.0,
      lineStyle: 'solid',
      historyOpacity: 0.82,
      showFirstWeekShade: false,
      showPriceLabels: false,
    },
    dualMA: {
      shortPeriod: 20,
      midPeriod: 60,
      longPeriod: 120,
      shortHex: '#94A3B8',
      midHex: '#2962FF',
      longHex: '#A855F7',
      lineWidth: 1.15,
    },
    orderSignalV3: {
      ultraShortFilterHours: 24,
      showSRLines: true,
      showOscBadge: true,
      vwapMult: 1.28,
    },
  });

  const DEFAULT_CANDLE_STYLE = Object.freeze({
    useCustomColors: false,
    upBodyHex: '#4CAF50',
    downBodyHex: '#E53935',
    upWickHex: '#4CAF50',
    downWickHex: '#E53935',
    showLastPriceLine: true,
    showCountdown: true,
  });

  const DEFAULT_FIB_SETTINGS = Object.freeze({
    extendRight: false,
    showLabels: true,
    showPrices: true,
    fillOpacity: 0.08,
    levels: [
      { ratio: 0, color: '#787B86', enabled: true },
      { ratio: 0.236, color: '#F23645', enabled: true },
      { ratio: 0.382, color: '#FF9800', enabled: true },
      { ratio: 0.5, color: '#4CAF50', enabled: true },
      { ratio: 0.618, color: '#089981', enabled: true },
      { ratio: 0.705, color: '#2962FF', enabled: true },
      { ratio: 0.786, color: '#2962FF', enabled: true },
      { ratio: 1, color: '#787B86', enabled: true },
      { ratio: 1.618, color: '#2962FF', enabled: true },
    ],
  });

  function structuredCloneSafe(v) {
    return JSON.parse(JSON.stringify(v));
  }

  function mergeDeep(base, patch) {
    if (!patch || typeof patch !== 'object' || Array.isArray(patch)) return structuredCloneSafe(base);
    const out = structuredCloneSafe(base);
    for (const [k, v] of Object.entries(patch)) {
      if (v !== undefined && v !== null) {
        if (typeof v === 'object' && !Array.isArray(v) && out[k] && typeof out[k] === 'object' && !Array.isArray(out[k])) {
          out[k] = mergeDeep(out[k], v);
        } else {
          out[k] = v;
        }
      }
    }
    return out;
  }

  function readJSON(storage, key, fallback) {
    try {
      const raw = storage?.getItem?.(key);
      if (!raw) return typeof fallback === 'function' ? fallback() : structuredCloneSafe(fallback);
      return mergeDeep(typeof fallback === 'function' ? fallback() : fallback, JSON.parse(raw));
    } catch {
      return typeof fallback === 'function' ? fallback() : structuredCloneSafe(fallback);
    }
  }

  function writeJSON(storage, key, value) {
    try { storage?.setItem?.(key, JSON.stringify(value)); } catch {}
  }

  const api = {
    STORAGE_KEYS, THEME_PRESETS, ACCENT_PRESETS, GLASS_MODES, PALETTES,
    DEFAULT_OVERLAY_CONFIG, DEFAULT_INDICATOR_SETTINGS, DEFAULT_CANDLE_STYLE, DEFAULT_FIB_SETTINGS,
    hexAlpha, resolvePalette, applyPaletteToElement, readJSON, writeJSON, mergeDeep, structuredCloneSafe,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else window.SpikeTerminalThemes = api;
})();
