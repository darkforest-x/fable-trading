"""Calendar range routing contracts; behavioral fixtures execute in native Pine.

The native fixture calls the production calendarMonday function, including the
reported ETH prices, incomplete-source-week and DST/calendar-edge cases.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = (ROOT / 'yoyo/evaluation/pine/monday_range_v2_42.pine').read_text()
NEW = (ROOT / 'yoyo/evaluation/pine/monday_range_v2_43.pine').read_text()


def test_signal_trade_and_profile_engines_unchanged():
    anchor = '// ---- Closed 15m key-level engine'
    assert NEW[NEW.index(anchor):] == OLD[OLD.index(anchor):]


def test_range_uses_source_context_and_closed_snapshots():
    code = NEW[NEW.index('calendarMonday(int'):NEW.index('// Leave other modules')]
    assert 'chart.' not in code
    assert 'sourceAt >= start and sourceEnd <= finish' in code
    assert 'firstSeen <= start' in code
    assert 'weekStart != start' in code
    assert 'confirmedCalendarMonday(), lookahead=barmerge.lookahead_on' in code
    assert 'at <= rangeObservedAt ? CalendarMonday.new' in code
    assert 'monHigh := high' not in NEW and 'monLow := low' not in NEW


def test_daily_timezone_and_cross_boundary_wicks():
    assert 'string tz = tzOpt == "交易所时区" ? syminfo.timezone : tzOpt' in NEW
    assert 'timeframe.in_seconds(timeframe.main_period) >= 86400' not in NEW
    assert 'time >= monday.readyAt and time < wick1618Expires' in NEW
    assert 'int d = dayofmonth(sourceAt, zone) - daysAfterMonday' in NEW
    assert 'timestamp(zone, y, m, d + 7, 0, 0)' in NEW


def test_expired_latest_lines_are_cleared():
    code = NEW[NEW.index('// ---- Fibonacci on the latest Monday range'):NEW.index('// ---- Closed 15m key-level engine')]
    assert code.index('if barstate.islast') < code.index('fibLines.clear()') < code.index('if showFib and mondayAvailable')
    assert 'V243_QA' not in NEW
