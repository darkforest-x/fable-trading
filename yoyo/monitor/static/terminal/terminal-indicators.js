/* 1:1 Web port of SpikeDesktop SpikeCloudV19Engine.swift + Indicators.swift.
 * Pure, deterministic, strictly causal indicator engine supporting live updates & Bar Replay cutoffs. */
(() => {
  'use strict';

  const STEP_4H = 14400;
  const STEP_12H = 43200;
  const DAY_SEC = 86400;
  const PERIOD_SECONDS = Object.freeze({
    '1m': 60, '3m': 180, '5m': 300, '15m': 900, '30m': 1800,
    '1H': 3600, '4H': 14400, '12H': 43200, '1D': 86400,
  });

  const themesMod = (typeof module !== 'undefined' && module.exports)
    ? require('./terminal-themes.js')
    : (typeof window !== 'undefined' ? window.SpikeTerminalThemes : null);

  const hexAlpha = themesMod?.hexAlpha || ((hex, a = 1) => `${hex}`);

  function shortSymbol(symbol) {
    return String(symbol || '').toUpperCase().replace(/-(USDT|USD)-SWAP$/, '').replace(/USDT\.P$/, '');
  }

  // ---- DST-aware timezone calendar helpers (cached for O(1) amortized lookup) ----
  const dtfCache = new Map();
  function getDTF(tz) {
    if (!dtfCache.has(tz)) {
      dtfCache.set(tz, new Intl.DateTimeFormat('en-US', {
        timeZone: tz,
        year: 'numeric', month: '2-digit', day: '2-digit',
        weekday: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit',
        hourCycle: 'h23',
      }));
    }
    return dtfCache.get(tz);
  }

  const WEEKDAY_MAP = { Sun: 1, Mon: 2, Tue: 3, Wed: 4, Thu: 5, Fri: 6, Sat: 7 };

  function tzParts(epochSec, tz = 'America/New_York') {
    const parts = getDTF(tz).formatToParts(new Date(epochSec * 1000));
    const out = {};
    for (const p of parts) {
      if (p.type !== 'literal') out[p.type] = p.value;
    }
    return {
      year: Number(out.year),
      month: Number(out.month),
      day: Number(out.day),
      weekday: WEEKDAY_MAP[out.weekday] || 1, // Sun=1, Mon=2 ... Sat=7
      hour: Number(out.hour) % 24,
      minute: Number(out.minute),
      second: Number(out.second),
    };
  }

  // Convert local wall-clock (year, month, day, 00:00:00) in `tz` to exact UTC epoch seconds.
  const midnightCache = new Map();
  function tzMidnightEpoch(year, month, day, tz = 'America/New_York') {
    const key = `${tz}|${year}-${month}-${day}`;
    if (midnightCache.has(key)) return midnightCache.get(key);
    // Start with UTC midnight guess and refine twice via tz offset (exact across DST transitions)
    let guess = Date.UTC(year, month - 1, day, 0, 0, 0) / 1000;
    for (let iter = 0; iter < 3; iter++) {
      const p = tzParts(guess, tz);
      const localAsUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) / 1000;
      const targetAsUtc = Date.UTC(year, month - 1, day, 0, 0, 0) / 1000;
      const diff = targetAsUtc - localAsUtc;
      if (Math.abs(diff) < 1) break;
      guess += diff;
    }
    if (midnightCache.size > 4096) midnightCache.clear();
    midnightCache.set(key, guess);
    return guess;
  }

  const nyDayCache = new Map();
  function nyMondayBounds(epochSec) {
    // Bucket by 6h chunks? Better: bucket by UTC hour since NY midnight moves only by DST hour;
    // Actually bucket by exact NY date via simple UTC-day + check, or cache per 3600s!
    const hourKey = Math.floor(epochSec / 3600);
    if (nyDayCache.has(hourKey)) return nyDayCache.get(hourKey);
    const p = tzParts(epochSec, 'America/New_York');
    const offsetDays = (p.weekday + 5) % 7; // Mon->0, Tue->1, ..., Sun->6
    const monDate = new Date(Date.UTC(p.year, p.month - 1, p.day - offsetDays));
    const my = monDate.getUTCFullYear(), mm = monDate.getUTCMonth() + 1, md = monDate.getUTCDate();
    const tueDate = new Date(Date.UTC(my, mm - 1, md + 1));
    const nextMonDate = new Date(Date.UTC(my, mm - 1, md + 7));
    const start = tzMidnightEpoch(my, mm, md, 'America/New_York');
    const ready = tzMidnightEpoch(tueDate.getUTCFullYear(), tueDate.getUTCMonth() + 1, tueDate.getUTCDate(), 'America/New_York');
    const expires = tzMidnightEpoch(nextMonDate.getUTCFullYear(), nextMonDate.getUTCMonth() + 1, nextMonDate.getUTCDate(), 'America/New_York');
    const key = `${String(my).padStart(4, '0')}-${String(mm).padStart(2, '0')}-${String(md).padStart(2, '0')}`;
    const res = { start, ready, expires, key, weekday: p.weekday };
    if (nyDayCache.size > 20000) nyDayCache.clear();
    nyDayCache.set(hourKey, res);
    return res;
  }

  function isNyMonday(epochSec, periodSec) {
    const b = nyMondayBounds(epochSec);
    if (b.weekday === 2) return true;
    if (periodSec >= DAY_SEC) {
      return nyMondayBounds(epochSec + periodSec * 0.5).weekday === 2;
    }
    return false;
  }

  function isNyWeekend(epochSec) {
    const wd = nyMondayBounds(epochSec).weekday;
    return wd === 1 || wd === 7;
  }

  // ---- Basic SMA / EMA / Cloud Band Segments ----

  function computeSMA(candles, period, step) {
    const n = candles.length;
    const out = new Array(n).fill(null);
    if (!n || period <= 0) return out;
    let runStart = 0, sum = 0;
    for (let i = 0; i < n; i++) {
      if (i > 0 && Math.abs((candles[i].time - candles[i - 1].time) - step) > 1e-3) {
        runStart = i;
        sum = 0;
      }
      sum += candles[i].close;
      const runLen = i - runStart + 1;
      if (runLen > period) sum -= candles[i - period].close;
      if (runLen >= period) out[i] = sum / period;
    }
    return out;
  }

  function computeEMA(candles, period, step) {
    const n = candles.length;
    const out = new Array(n).fill(null);
    if (!n || period <= 0) return out;
    const k = 2 / (period + 1);
    let current = null, prevTime = null;
    for (let i = 0; i < n; i++) {
      const c = candles[i];
      if (prevTime !== null && Math.abs((c.time - prevTime) - step) > 1e-3) {
        current = null;
      }
      current = current === null ? c.close : current + (c.close - current) * k;
      out[i] = current;
      prevTime = c.time;
    }
    return out;
  }

  function buildCloudSegments(candles, ema20, ema50, step) {
    const result = [];
    let pts = [];
    let bull = null;
    const flush = () => {
      if (pts.length > 1 && bull !== null) {
        result.push({ bullish: bull, points: pts });
      }
      pts = [];
      bull = null;
    };
    for (let i = 0; i < candles.length; i++) {
      const a = ema20[i], b = ema50[i];
      if (!Number.isFinite(a) || !Number.isFinite(b)) { flush(); continue; }
      const pt = { time: candles[i].time, ema20: a, ema50: b };
      if (pts.length > 0) {
        const prev = pts[pts.length - 1];
        if (Math.abs((pt.time - prev.time) - step) > 1e-3) {
          flush();
        } else {
          const prevDiff = prev.ema20 - prev.ema50;
          const nextDiff = pt.ema20 - pt.ema50;
          if (prevDiff * nextDiff < 0) {
            const denom = prevDiff - nextDiff;
            const ratio = denom !== 0 ? prevDiff / denom : 0.5;
            const crossTime = prev.time + (pt.time - prev.time) * ratio;
            const crossVal = prev.ema20 + (pt.ema20 - prev.ema20) * ratio;
            const cross = { time: crossTime, ema20: crossVal, ema50: crossVal };
            pts.push(cross);
            flush();
            pts.push(cross);
            bull = nextDiff >= 0;
          }
        }
      }
      if (bull === null) bull = a >= b;
      pts.push(pt);
    }
    flush();
    return result;
  }

  function computeIndicators(candles, period, { needMA = false, needCloud = true, maSettings } = {}) {
    if (!candles || !candles.length || (!needMA && !needCloud)) {
      return { fingerprint: '', averages: [], cloudSegments: [] };
    }
    const step = PERIOD_SECONDS[period] || 900;
    const ms = maSettings || themesMod?.DEFAULT_INDICATOR_SETTINGS?.dualMA || {
      shortPeriod: 20, midPeriod: 60, longPeriod: 120,
      shortHex: '#94A3B8', midHex: '#2962FF', longHex: '#A855F7', lineWidth: 1.15,
    };
    const averages = [];
    if (needMA) {
      const p1 = Math.max(2, Math.min(500, Math.round(ms.shortPeriod || 20)));
      const p2 = Math.max(2, Math.min(500, Math.round(ms.midPeriod || 60)));
      const p3 = Math.max(2, Math.min(500, Math.round(ms.longPeriod || 120)));
      const specs = [
        { kind: 'sma', period: p1, label: `SMA${p1}`, color: hexAlpha(ms.shortHex, 0.78) },
        { kind: 'ema', period: p1, label: `EMA${p1}`, color: hexAlpha(ms.shortHex, 0.50) },
        { kind: 'sma', period: p2, label: `SMA${p2}`, color: hexAlpha(ms.midHex, 0.75) },
        { kind: 'ema', period: p2, label: `EMA${p2}`, color: hexAlpha(ms.midHex, 0.48) },
        { kind: 'sma', period: p3, label: `SMA${p3}`, color: hexAlpha(ms.longHex, 0.68) },
        { kind: 'ema', period: p3, label: `EMA${p3}`, color: hexAlpha(ms.longHex, 0.42) },
      ];
      for (const sp of specs) {
        const values = sp.kind === 'sma'
          ? computeSMA(candles, sp.period, step)
          : computeEMA(candles, sp.period, step);
        averages.push({ ...sp, values });
      }
    }
    let cloudSegments = [];
    if (needCloud) {
      const e20 = averages.find(a => a.kind === 'ema' && a.period === 20)?.values || computeEMA(candles, 20, step);
      const e50 = computeEMA(candles, 50, step);
      cloudSegments = buildCloudSegments(candles, e20, e50, step);
    }
    const last = candles[candles.length - 1];
    const fingerprint = `${candles.length}|${period}|${candles[0].time}|${last.time}|${last.close}|${needMA}|${needCloud}|${ms.shortPeriod}|${ms.midPeriod}|${ms.longPeriod}`;
    return { fingerprint, averages, cloudSegments };
  }

  // ---- SPIKE Cloud V1.9 Engine (1:1 port of SpikeCloudV19Engine.swift) ----

  function buildWeeks(candles, period, h4Candles, backendWeeks, cutoffTime) {
    const periodSec = PERIOD_SECONDS[period] || 900;
    const byKey = new Map();

    function deriveWeeks(source, barSeconds, requireComplete) {
      const accums = new Map();
      for (let i = 0; i < source.length; i++) {
        const c = source[i];
        if (c.time >= cutoffTime) continue;
        const probeTime = barSeconds >= DAY_SEC ? (c.time + barSeconds * 0.5) : c.time;
        const b = nyMondayBounds(probeTime);
        const inMonday = barSeconds >= DAY_SEC
          ? isNyMonday(c.time, barSeconds)
          : (c.time >= b.start && c.time < b.ready);
        if (!inMonday) continue;
        const cur = accums.get(b.key);
        if (cur) {
          if (c.high > cur.hi) cur.hi = c.high;
          if (c.low < cur.lo) cur.lo = c.low;
          cur.bars += 1;
        } else {
          accums.set(b.key, { start: b.start, ready: b.ready, expires: b.expires, hi: c.high, lo: c.low, bars: 1 });
        }
      }
      const minBars = requireComplete ? Math.max(1, Math.round((DAY_SEC / barSeconds) * 0.75)) : 1;
      for (const [k, a] of accums.entries()) {
        if (a.ready <= cutoffTime && a.hi > a.lo && a.bars >= minBars) {
          const span = a.hi - a.lo;
          byKey.set(k, {
            weekKey: k, startTime: a.start, readyTime: a.ready, expiresTime: a.expires,
            high: a.hi, low: a.lo, upper1618: a.hi + 0.618 * span, lower1618: a.lo - 0.618 * span,
          });
        }
      }
    }

    if (periodSec > STEP_4H) deriveWeeks(candles, periodSec, false);
    if (h4Candles && h4Candles.length) deriveWeeks(h4Candles, STEP_4H, true);
    if (periodSec <= STEP_4H) deriveWeeks(candles, periodSec, true);

    for (const w of (backendWeeks || [])) {
      if (!w || w.state !== 'ready') continue;
      const hi = Number(w.high), lo = Number(w.low);
      if (!Number.isFinite(hi) || !Number.isFinite(lo) || hi <= lo) continue;
      const readySec = Number(w.end_ms ?? w.endMs) / 1000;
      const startSec = Number(w.start_ms ?? w.startMs) / 1000;
      const expSec = Number(w.expires_ms ?? w.expiresMs) / 1000;
      if (!Number.isFinite(readySec) || readySec > cutoffTime) continue;
      const span = hi - lo;
      byKey.set(w.week, {
        weekKey: w.week, startTime: startSec, readyTime: readySec, expiresTime: expSec,
        high: hi, low: lo,
        upper1618: Number.isFinite(Number(w.upper)) ? Number(w.upper) : hi + 0.618 * span,
        lower1618: Number.isFinite(Number(w.lower)) ? Number(w.lower) : lo - 0.618 * span,
      });
    }

    return Array.from(byKey.values()).sort((a, b) => a.startTime - b.startTime);
  }

  function aggregateBars(source, barSeconds, targetStep, cutoffTime) {
    if (!source || !source.length || barSeconds > targetStep + 1e-6) return [];
    if (Math.abs(barSeconds - targetStep) < 1) {
      return source.filter(c => c.time + targetStep <= cutoffTime + 1);
    }
    const buckets = new Map();
    for (let i = 0; i < source.length; i++) {
      const bar = source[i];
      if (bar.time + barSeconds > cutoffTime + 1) continue;
      const bucketStart = Math.floor(bar.time / targetStep) * targetStep;
      const cur = buckets.get(bucketStart);
      if (cur) {
        if (bar.time < cur.firstT) { cur.o = bar.open; cur.firstT = bar.time; }
        if (bar.time >= cur.lastT) { cur.c = bar.close; cur.lastT = bar.time; }
        if (bar.high > cur.h) cur.h = bar.high;
        if (bar.low < cur.l) cur.l = bar.low;
        cur.v += bar.volume || 0;
        cur.count += 1;
      } else {
        buckets.set(bucketStart, {
          o: bar.open, h: bar.high, l: bar.low, c: bar.close, v: bar.volume || 0,
          firstT: bar.time, lastT: bar.time, count: 1,
        });
      }
    }
    const minExpected = Math.max(1, Math.round((targetStep / barSeconds) * 0.75));
    const out = [];
    for (const [t, b] of buckets.entries()) {
      if (b.count >= minExpected && (t + targetStep) <= cutoffTime + 1) {
        out.push({ time: t, open: b.o, high: b.h, low: b.l, close: b.c, volume: b.v, confirmed: true });
      }
    }
    return out.sort((a, b) => a.time - b.time);
  }

  function resolveEvalBars(planTf, candles, period, h4Candles, h1Candles, m15Candles, cutoffTime) {
    const targetStep = PERIOD_SECONDS[planTf] || STEP_12H;
    const periodSec = PERIOD_SECONDS[period] || 900;
    const byTime = new Map();
    const putAll = (arr) => { for (const b of arr) byTime.set(b.time, b); };

    if (planTf === '12H') {
      if (m15Candles?.length) putAll(aggregateBars(m15Candles, 900, targetStep, cutoffTime));
      if (h1Candles?.length) putAll(aggregateBars(h1Candles, 3600, targetStep, cutoffTime));
      if (h4Candles?.length) putAll(aggregateBars(h4Candles, STEP_4H, targetStep, cutoffTime));
    } else if (planTf === '4H') {
      if (h4Candles?.length) putAll(aggregateBars(h4Candles, STEP_4H, targetStep, cutoffTime));
    } else if (planTf === '1H') {
      if (h1Candles?.length) putAll(aggregateBars(h1Candles, 3600, targetStep, cutoffTime));
    } else if (planTf === '15m') {
      if (m15Candles?.length) putAll(aggregateBars(m15Candles, 900, targetStep, cutoffTime));
    }
    if (periodSec <= targetStep + 1e-6) {
      putAll(aggregateBars(candles, periodSec, targetStep, cutoffTime));
    }
    return Array.from(byTime.values()).sort((a, b) => a.time - b.time);
  }

  function buildPlans({
    symbol, candles, period, h4Candles, h1Candles, m15Candles,
    planTimeframe, lock12HCloudDirection, weeks, backendSignals, stopPct, cutoffTime,
  }) {
    const periodSec = PERIOD_SECONDS[period] || 900;
    const evalBars = resolveEvalBars(planTimeframe, candles, period, h4Candles, h1Candles, m15Candles, cutoffTime);
    const evalStep = PERIOD_SECONDS[planTimeframe] || STEP_12H;
    const use12HCloud = planTimeframe === '12H' || Boolean(lock12HCloudDirection);
    const split12HCloud = use12HCloud && planTimeframe !== '12H';
    const boxStep = use12HCloud ? STEP_12H : evalStep;
    const a20 = 2 / 21, a50 = 2 / 51;

    const state12ByOpen = new Map();
    if (split12HCloud) {
      const bars12H = resolveEvalBars('12H', candles, period, h4Candles, h1Candles, m15Candles, cutoffTime);
      if (bars12H.length) {
        let e20 = bars12H[0].close, e50 = bars12H[0].close, cnt = 0, prevT = null;
        for (const b12 of bars12H) {
          if (prevT !== null && Math.abs((b12.time - prevT) - STEP_12H) > 1) {
            e20 = b12.close; e50 = b12.close; cnt = 0;
          }
          e20 += (b12.close - e20) * a20;
          e50 += (b12.close - e50) * a50;
          cnt += 1;
          state12ByOpen.set(Math.round(b12.time), { cur20: e20, cur50: e50, count: cnt });
          prevT = b12.time;
        }
      }
    }

    const nEval = evalBars.length;
    const prev20Arr = new Float64Array(nEval);
    const prev50Arr = new Float64Array(nEval);
    const cur20Arr = new Float64Array(nEval);
    const cur50Arr = new Float64Array(nEval);
    const countArr = new Int32Array(nEval);
    const closeByKeyTime = new Map();

    if (nEval > 0) {
      let e20 = evalBars[0].close, e50 = evalBars[0].close, cnt = 0, prevT = null;
      for (let i = 0; i < nEval; i++) {
        const bar = evalBars[i];
        closeByKeyTime.set(Math.round(bar.time), bar.close);
        if (prevT !== null && Math.abs((bar.time - prevT) - evalStep) > 1) {
          e20 = bar.close; e50 = bar.close; cnt = 0;
        }
        prev20Arr[i] = e20; prev50Arr[i] = e50;
        e20 += (bar.close - e20) * a20;
        e50 += (bar.close - e50) * a50;
        cnt += 1;
        cur20Arr[i] = e20; cur50Arr[i] = e50; countArr[i] = cnt;
        prevT = bar.time;
      }
    }

    function simulatePlanExcursion(confirmedAt, side, entry, stop, risk) {
      if (!nEval) {
        let peak = 0, endT = null, exitEndT = null;
        for (const c of candles) {
          if (c.time < confirmedAt || c.time >= cutoffTime) continue;
          const adv = side === 1 ? c.low : c.high;
          const fav = side === 1 ? c.high : c.low;
          const openR = (c.open - entry) * side / risk;
          const openStop = (c.open - stop) * side <= 0;
          if (openStop || (adv - stop) * side <= 0) {
            peak = Math.max(peak, openR);
            endT = c.time;
            exitEndT = openStop ? c.time : (c.time + periodSec);
            break;
          }
          peak = Math.max(peak, (fav - entry) * side / risk);
        }
        return { peakR: peak, endedAt: endT, exitBarEnd: exitEndT, ended: endT !== null };
      }

      let peak = 0, endT = null, exitEndT = null, through = confirmedAt;
      let lo = 0, hi = nEval;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (evalBars[mid].time < confirmedAt - 1) lo = mid + 1; else hi = mid;
      }
      for (let i = lo; i < nEval; i++) {
        const bar = evalBars[i];
        if (bar.time >= cutoffTime) break;
        if (Math.abs(bar.time - through) > 1) {
          endT = through; exitEndT = through; break;
        }
        let p20, p50;
        if (split12HCloud) {
          const prev12Key = Math.round(Math.floor(bar.time / STEP_12H) * STEP_12H - STEP_12H);
          const prev12 = state12ByOpen.get(prev12Key);
          if (!prev12) { endT = through; exitEndT = through; break; }
          p20 = prev12.cur20; p50 = prev12.cur50;
        } else {
          p20 = prev20Arr[i]; p50 = prev50Arr[i];
        }
        const crossPrice = ((1 - a50) * p50 - (1 - a20) * p20) / (a20 - a50);
        const eps = 2.220446049250313e-16 * Math.max(1, Math.abs(p20), Math.abs(p50)) * 8 / (a20 - a50);
        const adverse = side === 1 ? bar.low : bar.high;
        const favorable = side === 1 ? bar.high : bar.low;
        const openStop = (bar.open - stop) * side <= 0;
        const openFlip = (bar.open - crossPrice) * side < -eps;
        const hitStop = (adverse - stop) * side <= 0;
        const hitFlip = (adverse - crossPrice) * side < -eps;
        const openR = (bar.open - entry) * side / risk;
        if (openStop || openFlip || hitStop || hitFlip) {
          const atOpen = openStop || openFlip;
          peak = Math.max(peak, openR);
          endT = bar.time;
          exitEndT = atOpen ? bar.time : (bar.time + evalStep);
          break;
        }
        peak = Math.max(peak, (favorable - entry) * side / risk);
        through = bar.time + evalStep;
      }

      // Live in-progress eval bar
      if (endT === null && through < cutoffTime) {
        let last20 = NaN, last50 = NaN;
        if (split12HCloud) {
          const livePrev12Key = Math.round(Math.floor(through / STEP_12H) * STEP_12H - STEP_12H);
          const s12 = state12ByOpen.get(livePrev12Key);
          if (s12) { last20 = s12.cur20; last50 = s12.cur50; }
        } else if (nEval > 0) {
          last20 = cur20Arr[nEval - 1]; last50 = cur50Arr[nEval - 1];
        }
        const hasCloud = Number.isFinite(last20) && Number.isFinite(last50);
        const crossPrice = hasCloud ? ((1 - a50) * last50 - (1 - a20) * last20) / (a20 - a50) : NaN;
        const eps = hasCloud ? 2.220446049250313e-16 * Math.max(1, Math.abs(last20), Math.abs(last50)) * 8 / (a20 - a50) : 0;
        const liveEnd = through + evalStep;
        let liveOpen = null, liveHigh = -Infinity, liveLow = Infinity;
        for (const c of candles) {
          if (c.time >= through && c.time < Math.min(liveEnd, cutoffTime)) {
            if (liveOpen === null) liveOpen = c.open;
            if (c.high > liveHigh) liveHigh = c.high;
            if (c.low < liveLow) liveLow = c.low;
          }
        }
        if (liveOpen !== null && Number.isFinite(liveHigh) && Number.isFinite(liveLow)) {
          const adverse = side === 1 ? liveLow : liveHigh;
          const favorable = side === 1 ? liveHigh : liveLow;
          const openStop = (liveOpen - stop) * side <= 0;
          const openFlip = hasCloud && (liveOpen - crossPrice) * side < -eps;
          const hitStop = (adverse - stop) * side <= 0;
          const hitFlip = hasCloud && (adverse - crossPrice) * side < -eps;
          const openR = (liveOpen - entry) * side / risk;
          if (openStop || openFlip || hitStop || hitFlip) {
            const atOpen = openStop || openFlip;
            peak = Math.max(peak, openR);
            endT = through;
            exitEndT = atOpen ? through : Math.min(liveEnd, cutoffTime);
          } else {
            peak = Math.max(peak, (favorable - entry) * side / risk);
          }
        }
      }
      return { peakR: peak, endedAt: endT, exitBarEnd: exitEndT, ended: endT !== null };
    }

    const rawByConfirmed = new Map();
    const keyWindows = [];
    const modeTag = split12HCloud ? `12h-${planTimeframe}` : planTimeframe;

    if (nEval > 0 && weeks.length > 0) {
      let usedWeekKey = null, weekIdx = 0;
      for (let i = 0; i < nEval; i++) {
        const bar = evalBars[i];
        const barClose = bar.time + evalStep;
        let e20 = NaN, e50 = NaN, cloudReady = false;
        if (split12HCloud) {
          const prev12Key = Math.round(Math.floor(bar.time / STEP_12H) * STEP_12H - STEP_12H);
          const prev12 = state12ByOpen.get(prev12Key);
          if (prev12 && prev12.count + 1 >= 50) {
            e20 = prev12.cur20 + (bar.close - prev12.cur20) * a20;
            e50 = prev12.cur50 + (bar.close - prev12.cur50) * a50;
            cloudReady = true;
          }
        } else {
          e20 = cur20Arr[i]; e50 = cur50Arr[i]; cloudReady = countArr[i] >= 50;
        }
        while (weekIdx + 1 < weeks.length && weeks[weekIdx + 1].readyTime <= bar.time) weekIdx++;
        const w = weeks[weekIdx];
        const inWeek = bar.time >= w.readyTime && barClose <= w.expiresTime + 1;
        if (cloudReady && inWeek && usedWeekKey !== w.weekKey) {
          const { upper1618: upper, lower1618: lower } = w;
          let side = 0;
          if (e20 > e50 && bar.low < lower && lower < bar.close && bar.close < upper) side = 1;
          else if (e20 < e50 && lower < bar.close && bar.close < upper && upper < bar.high) side = -1;
          if (side !== 0) {
            const entry = side === 1 ? lower : upper;
            const stop = entry * (1 - side * stopPct);
            const target = side === 1 ? upper : lower;
            const risk = (entry - stop) * side;
            if (risk > 0 && (target - entry) * side > 0) {
              usedWeekKey = w.weekKey;
              const rr = (target - entry) * side / risk;
              const sim = simulatePlanExcursion(barClose, side, entry, stop, risk);
              const key = Math.round(barClose);
              rawByConfirmed.set(key, {
                id: `v19-${modeTag}-${key}-${side}`, keyAt: bar.time, confirmedAt: barClose,
                side, entry, confirmClose: bar.close, stop, target, risk, rr,
                peakR: sim.peakR, drawEnd: barClose + 12 * boxStep,
                endedAt: sim.endedAt, exitBarEnd: sim.exitBarEnd, ended: sim.ended,
              });
              keyWindows.push({ start: bar.time, end: barClose });
            }
          }
        }
      }
    }

    // Merge authoritative backend 12H cloud signals on default 12H mode
    if (planTimeframe === '12H' && Array.isArray(backendSignals)) {
      const symNorm = String(symbol || '').toUpperCase();
      for (const sig of backendSignals) {
        if (!sig || String(sig.symbol || '').toUpperCase() !== symNorm) continue;
        const confSec = Number(sig.confirmed_ms ?? sig.confirmedMs) / 1000;
        const keySec = Number(sig.signal_open_ms ?? sig.signalOpenMs) / 1000;
        const entry = Number(sig.entry), target = Number(sig.target), side = Number(sig.side);
        if (!Number.isFinite(confSec) || confSec > cutoffTime || !Number.isFinite(entry) || entry <= 0 || !Number.isFinite(target) || target <= 0 || (side !== 1 && side !== -1)) continue;
        const stop = Number.isFinite(Number(sig.stop)) ? Number(sig.stop) : entry * (1 - side * stopPct);
        const risk = Math.abs(entry - stop);
        if (!(risk > 0)) continue;
        const rr = Number.isFinite(Number(sig.planned_rr ?? sig.plannedRr)) ? Number(sig.planned_rr ?? sig.plannedRr) : Math.abs(target - entry) / risk;
        const sim = simulatePlanExcursion(confSec, side, entry, stop, risk);
        const k = Math.round(confSec);
        const resolvedClose = Number.isFinite(Number(sig.confirmation_close ?? sig.confirmationClose))
          ? Number(sig.confirmation_close ?? sig.confirmationClose)
          : (rawByConfirmed.get(k)?.confirmClose ?? closeByKeyTime.get(Math.round(keySec)) ?? null);
        rawByConfirmed.set(k, {
          id: `v19-api-${sig.id}`, keyAt: keySec, confirmedAt: confSec,
          side, entry, confirmClose: resolvedClose, stop, target, risk, rr,
          peakR: sim.peakR, drawEnd: confSec + 12 * evalStep,
          endedAt: sim.endedAt, exitBarEnd: sim.exitBarEnd, ended: sim.ended,
        });
        keyWindows.push({ start: keySec, end: confSec });
      }
    }

    const ordered = Array.from(rawByConfirmed.values())
      .filter(p => p.confirmedAt <= cutoffTime)
      .sort((a, b) => a.confirmedAt - b.confirmedAt);
    for (let i = 0; i < ordered.length - 1; i++) {
      ordered[i].drawEnd = Math.min(ordered[i].drawEnd, ordered[i + 1].confirmedAt);
    }

    const plans = ordered.map(rp => {
      const finish = rp.endedAt !== null ? Math.min(rp.drawEnd, rp.endedAt) : rp.drawEnd;
      const drawEndTime = Math.min(finish, cutoffTime);
      let inclusiveFinish = rp.drawEnd;
      if (rp.endedAt !== null) {
        const exitEnd = Math.max(rp.endedAt, rp.exitBarEnd ?? rp.endedAt, rp.confirmedAt + evalStep);
        inclusiveFinish = Math.min(rp.drawEnd, exitEnd);
      }
      return {
        id: rp.id, keyBarTime: rp.keyAt, confirmedTime: rp.confirmedAt,
        side: rp.side, entry: rp.entry, confirmClose: rp.confirmClose,
        stop: rp.stop, target: rp.target, risk: rp.risk, plannedRR: rp.rr,
        peakR: rp.peakR, drawEndTime,
        inclusiveDrawEndTime: Math.min(inclusiveFinish, cutoffTime),
        ended: rp.ended,
      };
    });

    return { plans, keyWindows };
  }

  // ---- Stoch(5,3,3) Outside-Boundary Fanshen Markers (✓ / ×) ----

  function buildFanshenMarkers(candles, weeks, cutoffTime, boundary = 'mondayBounds') {
    const n = candles.length;
    if (n < 12 || !weeks.length) return [];
    const rawK = new Float64Array(n).fill(NaN);
    for (let i = 4; i < n; i++) {
      let hi = -Infinity, lo = Infinity;
      for (let j = i - 4; j <= i; j++) {
        if (candles[j].high > hi) hi = candles[j].high;
        if (candles[j].low < lo) lo = candles[j].low;
      }
      const span = hi - lo;
      rawK[i] = span > 1e-12 ? ((candles[i].close - lo) / span) * 100 : 50;
    }
    const kArr = new Float64Array(n).fill(NaN);
    for (let i = 6; i < n; i++) {
      const a = rawK[i - 2], b = rawK[i - 1], c = rawK[i];
      if (Number.isFinite(a) && Number.isFinite(b) && Number.isFinite(c)) kArr[i] = (a + b + c) / 3;
    }
    const dArr = new Float64Array(n).fill(NaN);
    for (let i = 8; i < n; i++) {
      const a = kArr[i - 2], b = kArr[i - 1], c = kArr[i];
      if (Number.isFinite(a) && Number.isFinite(b) && Number.isFinite(c)) dArr[i] = (a + b + c) / 3;
    }

    const out = [];
    let weekIdx = 0;
    for (let i = 9; i < n; i++) {
      const bar = candles[i];
      if (bar.time >= cutoffTime) break;
      if (isNyWeekend(bar.time)) continue;
      const kNow = kArr[i], dNow = dArr[i], kPrev = kArr[i - 1], dPrev = dArr[i - 1];
      if (!Number.isFinite(kNow) || !Number.isFinite(dNow) || !Number.isFinite(kPrev) || !Number.isFinite(dPrev)) continue;
      const crossUp = kNow > dNow && kPrev <= dPrev;
      const crossDown = kNow < dNow && kPrev >= dPrev;
      const longSig = crossUp && kNow < 20 && dNow < 20;
      const shortSig = crossDown && kNow > 80 && dNow > 80;
      if (!longSig && !shortSig) continue;

      while (weekIdx + 1 < weeks.length && weeks[weekIdx + 1].readyTime <= bar.time) weekIdx++;
      const w = weeks[weekIdx];
      if (bar.time < w.readyTime || bar.time >= w.expiresTime) continue;

      const loBound = boundary === 'mondayBounds' ? w.low : w.lower1618;
      const hiBound = boundary === 'mondayBounds' ? w.high : w.upper1618;
      if (longSig && bar.low < loBound) {
        out.push({ id: `fs-l-${Math.round(bar.time)}`, time: bar.time, price: bar.low, bullish: true });
      } else if (shortSig && bar.high > hiBound) {
        out.push({ id: `fs-s-${Math.round(bar.time)}`, time: bar.time, price: bar.high, bullish: false });
      }
    }
    return out;
  }

  // ---- 1:1 4H Main Trendline V1.3 Engine ----

  function resolveConfirmed4HBars(chartCandles, period, nativeH4Candles, cutoffTime) {
    const nowLimit = cutoffTime != null ? (cutoffTime + 1) : (Date.now() / 1000);
    const periodSec = PERIOD_SECONDS[period] || 900;
    const merged = new Map();
    for (const c of (nativeH4Candles || [])) {
      if (c.time + STEP_4H <= nowLimit) merged.set(c.time, c);
    }
    if (period === '4H') {
      for (const c of chartCandles) {
        if (c.time + STEP_4H <= nowLimit) merged.set(c.time, c);
      }
    } else if (periodSec < STEP_4H) {
      const buckets = new Map();
      for (const bar of chartCandles) {
        if (bar.time + periodSec > nowLimit) continue;
        const bucketStart = Math.floor(bar.time / STEP_4H) * STEP_4H;
        if (merged.has(bucketStart)) continue;
        const cur = buckets.get(bucketStart);
        if (cur) {
          if (bar.time < cur.firstT) { cur.o = bar.open; cur.firstT = bar.time; }
          if (bar.time >= cur.lastT) { cur.c = bar.close; cur.lastT = bar.time; }
          if (bar.high > cur.h) cur.h = bar.high;
          if (bar.low < cur.l) cur.l = bar.low;
          cur.v += bar.volume || 0;
          cur.count += 1;
        } else {
          buckets.set(bucketStart, { o: bar.open, h: bar.high, l: bar.low, c: bar.close, v: bar.volume || 0, firstT: bar.time, lastT: bar.time, count: 1 });
        }
      }
      const minExpected = Math.max(1, Math.round((STEP_4H / periodSec) * 0.75));
      for (const [k, v] of buckets.entries()) {
        if (v.count >= minExpected && (k + STEP_4H) <= nowLimit) {
          merged.set(k, { time: k, open: v.o, high: v.h, low: v.l, close: v.c, volume: v.v, confirmed: true });
        }
      }
    }
    return Array.from(merged.values()).sort((a, b) => a.time - b.time);
  }

  function track4HStream(bars, sign, isSupport, settings, cutoffTime) {
    const tlWindow = 360, tlTail = 24, tlGuide = settings.tlLeftGuide ? 72 : 0;
    const swing = Math.max(1, Math.min(12, Math.round(settings.tlSwing ?? 3)));
    const minSpan = Math.max(12, Math.min(240, Math.round(settings.tlMinSpan ?? 72)));
    const gap = Math.max(4, Math.min(60, Math.round(settings.tlGap ?? 24)));
    const nearAtr = Math.max(0.05, Math.min(2.0, Number(settings.tlNearAtr ?? 0.65)));
    const maxGap = Math.max(1.0, Math.min(30.0, Number(settings.tlMaxGap ?? 5.0)));
    const atrLen = 14;
    const n = bars.length;

    const atrArr = new Float64Array(n).fill(NaN);
    const trArr = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      const b = bars[i];
      if (i === 0) trArr[i] = b.high - b.low;
      else {
        const pc = bars[i - 1].close;
        trArr[i] = Math.max(b.high - b.low, Math.abs(b.high - pc), Math.abs(b.low - pc));
      }
    }
    if (n >= atrLen) {
      let sum = 0;
      for (let i = 0; i < atrLen; i++) sum += trArr[i];
      let rma = sum / atrLen;
      atrArr[atrLen - 1] = rma;
      for (let i = atrLen; i < n; i++) {
        rma = (rma * (atrLen - 1) + trArr[i]) / atrLen;
        atrArr[i] = rma;
      }
    }

    const wickArr = new Float64Array(n);
    const bodyArr = new Float64Array(n);
    const closeArr = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      const b = bars[i];
      if (sign > 0) {
        wickArr[i] = b.high; bodyArr[i] = Math.max(b.open, b.close); closeArr[i] = b.close;
      } else {
        wickArr[i] = -b.low; bodyArr[i] = -Math.min(b.open, b.close); closeArr[i] = -b.close;
      }
    }

    const levelAt = (cand, x) => cand.b.y + (cand.b.y - cand.a.y) * (x - cand.b.x) / (cand.b.x - cand.a.x);
    const outranks = (cand, other) => !other || cand.touches > other.touches || (cand.touches === other.touches && cand.fit < other.fit);

    function checkClean(cand, upTo) {
      let gapSum = 0, gapN = 0;
      for (let xi = cand.a.x; xi <= upTo; xi++) {
        const a = atrArr[xi];
        if (!Number.isFinite(a)) return false;
        const limit = levelAt(cand, xi);
        const w = wickArr[xi], bd = bodyArr[xi];
        if (w > limit + 0.30 * a || bd > limit + 0.10 * a) return false;
        if (a > 0) { gapSum += Math.max(limit - w, 0) / a; gapN += 1; }
      }
      cand.fit = gapN > 0 ? gapSum / gapN : 0;
      return cand.fit <= maxGap;
    }

    function pickCandidate(pivots, b, closing, x) {
      let best = null;
      const minSpanEff = Math.max(minSpan, 2 * gap);
      if (pivots.length < 2) return null;
      for (let idx = 0; idx < pivots.length - 1; idx++) {
        const a = pivots[idx];
        if (b.x - a.x >= minSpanEff && a.y - b.y >= 2.0 * b.vol) {
          const test = { a, b, touches: 2, fit: 0 };
          let lastTouch = a.x;
          for (let j = idx + 1; j < pivots.length; j++) {
            const mid = pivots[j];
            if (mid.x > b.x - gap) break;
            if (mid.x - lastTouch >= gap && Math.abs(mid.y - levelAt(test, mid.x)) <= nearAtr * mid.vol) {
              test.touches += 1; lastTouch = mid.x;
            }
          }
          if (test.touches >= 3 && closing <= levelAt(test, x)) {
            if (checkClean(test, x) && outranks(test, best)) best = test;
          }
        }
      }
      return best;
    }

    const pivots = [];
    let pending = null, due = null, current = null, ended = null, beyond = 0, seq = 0;
    const recs = [];

    for (let x = 0; x < n; x++) {
      const atrNow = atrArr[x];
      if (!Number.isFinite(atrNow)) continue;
      const closing = closeArr[x], barTime = bars[x].time;

      if (current && ended === null) {
        const val = levelAt(current, x);
        beyond = closing > val + 0.15 * atrNow ? (beyond + 1) : 0;
        const broken = beyond >= 2;
        if (broken || x - current.a.x >= tlWindow) {
          ended = x; beyond = 0; pending = null; due = null;
          if (recs.length) {
            recs[recs.length - 1].endedTime = barTime;
            recs[recs.length - 1].extended = broken;
          }
        }
      }
      if (ended !== null && x === ended + tlWindow && recs.length) {
        recs[recs.length - 1].extended = false;
      }

      if (x >= 2 * swing) {
        const c = x - swing, centerVal = wickArr[c];
        let isPivot = true;
        for (let k = c - swing; k < c; k++) { if (wickArr[k] > centerVal) { isPivot = false; break; } }
        if (isPivot) {
          for (let k = c + 1; k <= c + swing; k++) { if (wickArr[k] >= centerVal) { isPivot = false; break; } }
        }
        const pivotAtr = atrArr[c];
        if (isPivot && Number.isFinite(pivotAtr)) {
          const b = { x: c, t: bars[c].time, y: centerVal, vol: pivotAtr };
          while (pivots.length && x - pivots[0].x > tlWindow) pivots.shift();
          const active = current !== null && ended === null;
          let search = true;
          if (current && active) search = levelAt(current, x) - closing > 3.0 * atrNow;
          else if (ended !== null) search = b.x - ended >= gap;
          if (search && pivots.length >= 2) {
            const test = pickCandidate(pivots, b, closing, x);
            if (test) {
              const distinct = (current && active)
                ? (test.a.x > current.b.x && levelAt(test, x) < levelAt(current, x))
                : true;
              if (distinct && outranks(test, pending)) {
                if (!pending) due = x + 2 * swing;
                pending = test;
              }
            }
          }
          pivots.push(b);
        }
      }

      if (pending && due !== null && x >= due) {
        const active = current !== null && ended === null;
        const stillRelevant = (current && active)
          ? (levelAt(current, x) - closing > 3.0 * atrNow && levelAt(pending, x) < levelAt(current, x))
          : true;
        if (stillRelevant && x - pending.a.x <= tlWindow && closing <= levelAt(pending, x) && checkClean(pending, x)) {
          if (recs.length) {
            recs[recs.length - 1].cutTime = barTime;
            recs[recs.length - 1].extended = false;
          }
          current = pending;
          const startIdx = Math.max(0, pending.a.x - tlGuide);
          const startAt = pending.a.t - (pending.a.x - startIdx) * STEP_4H;
          seq += 1; ended = null; beyond = 0;
          recs.push({
            seq, startTime: startAt,
            aTime: pending.a.t, aPrice: sign * pending.a.y,
            bTime: pending.b.t, bPrice: sign * pending.b.y,
            bornTime: barTime, endedTime: null, cutTime: null, extended: false,
          });
        }
        pending = null; due = null;
      }
    }

    return recs.map((r, idx) => {
      const latest = idx === recs.length - 1;
      const isLive = latest && (r.endedTime === null || r.extended);
      let finish = r.bTime;
      if (r.endedTime !== null) finish = r.endedTime + tlTail * STEP_4H;
      else if (!latest && r.cutTime !== null) finish = r.cutTime;
      if (cutoffTime != null) finish = Math.min(finish, cutoffTime);
      return {
        id: `${isSupport ? 's' : 'r'}-${r.seq}-${Math.round(r.aTime)}`,
        seq: r.seq, startTime: r.startTime,
        aTime: r.aTime, aPrice: r.aPrice, bTime: r.bTime, bPrice: r.bPrice,
        bornTime: r.bornTime, endTime: Math.max(r.startTime + STEP_4H, finish),
        isLive, isSupport,
      };
    });
  }

  function compute4HTrendlines(chartCandles, period, nativeH4Candles, settings, cutoffTime) {
    const bars = resolveConfirmed4HBars(chartCandles, period, nativeH4Candles, cutoffTime);
    const minRequired = Math.max(30, Math.round(settings.tlMinSpan ?? 72) + Math.round(settings.tlSwing ?? 3) * 2);
    if (bars.length < minRequired) return [];
    const res = track4HStream(bars, 1, false, settings, cutoffTime);
    if (settings.tlShowSupport) {
      res.push(...track4HStream(bars, -1, true, settings, cutoffTime));
    }
    return res;
  }

  function computeV19({
    symbol, candles, period, backendWeeks = [], backendCloudSignals = [],
    h4Candles = [], h1Candles = [], m15Candles = [], settings, cutoffTime = null,
  }) {
    if (!candles || !candles.length) {
      return { fingerprint: '', weeks: [], plans: [], markers: [], keyCandleWindows: [], trendlines: [] };
    }
    const cs = settings || themesMod?.DEFAULT_INDICATOR_SETTINGS?.cloudV19 || {};
    const periodSec = PERIOD_SECONDS[period] || 900;
    const last = candles[candles.length - 1];
    const effectiveCutoff = cutoffTime != null ? cutoffTime : (last.time + periodSec);
    const baseSym = shortSymbol(symbol);
    const stopPct = Math.max(0.001, ((baseSym === 'BTC' || baseSym === 'ETH') ? (cs.btcEthStopPct ?? 1.5) : (cs.otherStopPct ?? 3.0)) / 100);

    const weeks = buildWeeks(candles, period, h4Candles, backendWeeks, effectiveCutoff);
    const { plans, keyWindows } = buildPlans({
      symbol, candles, period, h4Candles, h1Candles, m15Candles,
      planTimeframe: cs.planTimeframe || '12H',
      lock12HCloudDirection: cs.lock12HCloudDirection !== false,
      weeks, backendSignals: backendCloudSignals, stopPct, cutoffTime: effectiveCutoff,
    });
    const markers = buildFanshenMarkers(candles, weeks, effectiveCutoff, cs.markerBoundary || 'mondayBounds');
    const trendlines = compute4HTrendlines(candles, period, h4Candles, cs, cutoffTime);

    const fingerprint = `${symbol}|${period}|${candles.length}|${candles[0].time}|${last.time}|${last.close}|${backendWeeks.length}|${h4Candles.length}|${effectiveCutoff}`;
    return { fingerprint, weeks, plans, markers, keyCandleWindows: keyWindows, trendlines };
  }

  // ---- Month First Week 1.618 V1.5 & Monday 1.618 Projections ----

  function mergedMonthRanges(candles, period, authoritative = [], settings, cutoffTime = null) {
    const ms = settings || themesMod?.DEFAULT_INDICATOR_SETTINGS?.monthFib || { timezoneId: 'America/New_York' };
    const tz = ms.timezoneId || 'America/New_York';
    const periodSec = PERIOD_SECONDS[period] || 900;
    const byMonth = new Map();

    if (candles && candles.length) {
      const effectiveCutoff = cutoffTime != null ? cutoffTime : (candles[candles.length - 1].time + periodSec);
      const boundsCache = new Map();
      const accs = new Map();

      const getMonthBounds = (y, m) => {
        const ck = y * 100 + m;
        if (boundsCache.has(ck)) return boundsCache.get(ck);
        const firstSec = tzMidnightEpoch(y, m, 1, tz);
        const wd = tzParts(firstSec, tz).weekday;
        const addDays = (2 - wd + 7) % 7;
        const monDay = 1 + addDays;
        const start = tzMidnightEpoch(y, m, monDay, tz);
        const ready = tzMidnightEpoch(y, m, monDay + 7, tz);
        const nextY = m === 12 ? y + 1 : y, nextM = m === 12 ? 1 : m + 1;
        const expires = tzMidnightEpoch(nextY, nextM, 1, tz);
        const key = `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}`;
        const val = { start, ready, expires, key };
        boundsCache.set(ck, val);
        return val;
      };

      for (const bar of candles) {
        if (bar.time >= effectiveCutoff) continue;
        const probe = periodSec >= DAY_SEC ? (bar.time + periodSec * 0.5) : bar.time;
        const p = tzParts(probe, tz);
        const b = getMonthBounds(p.year, p.month);
        const barMid = bar.time + periodSec * 0.5;
        if (barMid < b.start || barMid >= b.ready) continue;
        const cur = accs.get(b.key);
        if (cur) {
          if (bar.high > cur.hi) cur.hi = bar.high;
          if (bar.low < cur.lo) cur.lo = bar.low;
        } else {
          accs.set(b.key, { month: b.key, start: b.start, ready: b.ready, expires: b.expires, hi: bar.high, lo: bar.low });
        }
      }

      for (const a of accs.values()) {
        if (a.ready <= effectiveCutoff && a.hi > a.lo) {
          const span = a.hi - a.lo;
          byMonth.set(a.month, {
            month: a.month, startMs: a.start * 1000, readyMs: a.ready * 1000, expiresMs: a.expires * 1000,
            high: a.hi, low: a.lo, upper: a.hi + 0.618 * span, lower: a.lo - 0.618 * span,
          });
        }
      }
    }

    if (tz === 'America/New_York') {
      for (const r of (authoritative || [])) {
        if (!r) continue;
        const startMs = Number(r.start_ms ?? r.startMs), readyMs = Number(r.ready_ms ?? r.readyMs), expiresMs = Number(r.expires_ms ?? r.expiresMs);
        const high = Number(r.high), low = Number(r.low), upper = Number(r.upper), lower = Number(r.lower);
        if (startMs < readyMs && readyMs < expiresMs && high > low && low > 0 && upper > high && lower < low) {
          byMonth.set(r.month, { month: r.month, startMs, readyMs, expiresMs, high, low, upper, lower });
        }
      }
    }
    return Array.from(byMonth.values()).sort((a, b) => a.startMs - b.startMs);
  }

  function monthLines(ranges, palette, settings, cutoffTime = null) {
    const ms = settings || themesMod?.DEFAULT_INDICATOR_SETTINGS?.monthFib || {};
    const valid = (ranges || [])
      .filter(r => r && r.high > r.low && (cutoffTime == null || (r.readyMs / 1000) <= cutoffTime))
      .sort((a, b) => a.startMs - b.startMs);
    const focus = valid.length ? valid[valid.length - 1].month : null;
    const lines = [], zones = [];
    const lw = Math.max(0.5, Math.min(3, Number(ms.lineWidth ?? 1)));
    const dash = ms.lineStyle === 'dashed' ? [5, 4] : ms.lineStyle === 'dotted' ? [1.5, 3] : null;
    const histAlpha = Math.max(0.15, Math.min(1, Number(ms.historyOpacity ?? 0.82)));

    for (const r of valid) {
      const startSec = r.startMs / 1000, readySec = r.readyMs / 1000;
      const exp = cutoffTime != null ? Math.min(r.expiresMs / 1000, cutoffTime) : (r.expiresMs / 1000);
      if (exp <= startSec) continue;
      if (ms.showFirstWeekShade) zones.push({ month: r.month, startTime: startSec, readyTime: Math.min(readySec, exp) });
      const isFocus = r.month === focus;
      const alpha = isFocus ? 1.0 : histAlpha;
      const showLabel = Boolean(ms.showPriceLabels && isFocus);
      lines.push({
        id: `mo-${r.month}-u1618`, title: '月首周上 1.618', price: r.upper,
        color: hexAlpha(ms.upper1618Hex || '#C94B53', 0.80 * alpha),
        startTime: startSec, endTime: exp, lineWidth: lw, dash, showLabel,
      });
      if (ms.showFirstWeekBounds) {
        lines.push({
          id: `mo-${r.month}-hi`, title: '月首周高', price: r.high,
          color: hexAlpha(ms.boundaryHex || '#6A707E', 0.68 * alpha),
          startTime: startSec, endTime: exp, lineWidth: lw, dash, showLabel,
        });
        lines.push({
          id: `mo-${r.month}-lo`, title: '月首周低', price: r.low,
          color: hexAlpha(ms.boundaryHex || '#6A707E', 0.68 * alpha),
          startTime: startSec, endTime: exp, lineWidth: lw, dash, showLabel,
        });
      }
      lines.push({
        id: `mo-${r.month}-l1618`, title: '月首周下 1.618', price: r.lower,
        color: hexAlpha(ms.lower1618Hex || '#C94B53', 0.80 * alpha),
        startTime: startSec, endTime: exp, lineWidth: lw, dash, showLabel,
      });
    }
    return { lines, zones };
  }

  function mondayLines(payload, historicalWeeks, { showInternal = false, showBounds = true, palette, cutoffTime = null, v19Weeks = [] } = {}) {
    const byWeek = new Map();
    const put = (w) => {
      if (!w) return;
      const hi = Number(w.high), lo = Number(w.low);
      if (!Number.isFinite(hi) || !Number.isFinite(lo) || hi <= lo) return;
      const span = hi - lo;
      const upper = Number.isFinite(Number(w.upper ?? w.upper1618)) ? Number(w.upper ?? w.upper1618) : hi + 0.618 * span;
      const lower = Number.isFinite(Number(w.lower ?? w.lower1618)) ? Number(w.lower ?? w.lower1618) : lo - 0.618 * span;
      const startMs = Number(w.start_ms ?? w.startMs ?? (w.startTime * 1000));
      const endMs = Number(w.end_ms ?? w.endMs ?? (w.readyTime * 1000));
      const expiresMs = Number(w.expires_ms ?? w.expiresMs ?? (w.expiresTime * 1000));
      const highMs = Number(w.high_ms ?? w.highMs ?? endMs);
      const lowMs = Number(w.low_ms ?? w.lowMs ?? endMs);
      const week = w.week || w.weekKey;
      if (!week || !Number.isFinite(endMs) || !Number.isFinite(expiresMs)) return;
      byWeek.set(week, { week, startMs, endMs, expiresMs, highMs, lowMs, high: hi, low: lo, upper, lower });
    };
    for (const w of (v19Weeks || [])) put(w);
    for (const w of (historicalWeeks || [])) { if (w.state === 'ready') put(w); }
    if (payload && payload.state === 'ready') put(payload);

    const eligible = Array.from(byWeek.values())
      .filter(w => cutoffTime == null || (w.endMs / 1000) <= cutoffTime)
      .sort((a, b) => a.startMs - b.startMs);
    const focusWeek = cutoffTime != null
      ? (eligible.length ? eligible[eligible.length - 1].week : null)
      : (payload?.week || (eligible.length ? eligible[eligible.length - 1].week : null));

    const lines = [];
    for (const w of eligible) {
      const isCurrent = w.week === focusWeek;
      const range = w.high - w.low;
      const baseStart = w.endMs / 1000;
      const highStart = (w.highMs || w.endMs) / 1000;
      const lowStart = (w.lowMs || w.endMs) / 1000;
      const midStart = Math.max(highStart, lowStart);
      const rawExp = w.expiresMs / 1000;
      const exp = cutoffTime != null ? Math.min(rawExp, cutoffTime) : rawExp;
      if (exp < baseStart) continue;
      const opacity = isCurrent ? 1.0 : 0.36;
      const lw = isCurrent ? 1.25 : 0.85;

      lines.push({
        id: `wk-${w.week}-u1618`, title: '周一上 1.618', price: w.upper,
        color: hexAlpha(palette.monday1618Upper, opacity),
        startTime: Math.min(highStart, exp), endTime: exp, lineWidth: lw, showLabel: isCurrent,
      });
      if (showBounds) {
        lines.push({
          id: `wk-${w.week}-hi`, title: '周一高', price: w.high,
          color: hexAlpha(palette.mondayRange, opacity),
          startTime: Math.min(highStart, exp), endTime: exp, lineWidth: isCurrent ? 1.0 : 0.75, showLabel: isCurrent,
        });
        lines.push({
          id: `wk-${w.week}-lo`, title: '周一低', price: w.low,
          color: hexAlpha(palette.mondayRange, opacity),
          startTime: Math.min(lowStart, exp), endTime: exp, lineWidth: isCurrent ? 1.0 : 0.75, showLabel: isCurrent,
        });
      }
      lines.push({
        id: `wk-${w.week}-l1618`, title: '周一下 1.618', price: w.lower,
        color: hexAlpha(palette.monday1618Lower, opacity),
        startTime: Math.min(lowStart, exp), endTime: exp, lineWidth: lw, showLabel: isCurrent,
      });

      if (showInternal && isCurrent) {
        const dash = [4, 4];
        lines.push({ id: `wk-${w.week}-u705`, title: '上 0.705', price: w.low + 0.705 * range, color: hexAlpha(palette.innerFibUpper, 0.85), startTime: Math.min(midStart, exp), endTime: exp, lineWidth: 1, dash, showLabel: true });
        lines.push({ id: `wk-${w.week}-u618`, title: '上 0.618', price: w.low + 0.618 * range, color: hexAlpha(palette.innerFibUpper, 0.85), startTime: Math.min(midStart, exp), endTime: exp, lineWidth: 1, dash, showLabel: true });
        lines.push({ id: `wk-${w.week}-mid`, title: 'EQ 0.5', price: w.low + 0.5 * range, color: palette.midpointLine, startTime: Math.min(baseStart, exp), endTime: exp, lineWidth: 1, dash, showLabel: true });
        lines.push({ id: `wk-${w.week}-l618`, title: '下 0.618', price: w.high - 0.618 * range, color: hexAlpha(palette.innerFibLower, 0.85), startTime: Math.min(midStart, exp), endTime: exp, lineWidth: 1, dash, showLabel: true });
        lines.push({ id: `wk-${w.week}-l705`, title: '下 0.705', price: w.high - 0.705 * range, color: hexAlpha(palette.innerFibLower, 0.85), startTime: Math.min(midStart, exp), endTime: exp, lineWidth: 1, dash, showLabel: true });
      }
    }
    return lines;
  }

  const api = {
    PERIOD_SECONDS,
    shortSymbol,
    nyMondayBounds,
    isNyMonday,
    isNyWeekend,
    computeSMA,
    computeEMA,
    buildCloudSegments,
    computeIndicators,
    computeV19,
    compute4HTrendlines,
    mergedMonthRanges,
    monthLines,
    mondayLines,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else window.SpikeTerminalIndicators = api;
})();
