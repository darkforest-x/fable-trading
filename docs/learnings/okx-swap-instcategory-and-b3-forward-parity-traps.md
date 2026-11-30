# 前向模拟复刻同族策略时须逐项核对隐式门控、合约类别与前端源标识契约

- **问题**：将全市场 6 年处女 OOS 通过的 `B3` 三步共振规则（急跌报警 72h + BTC 4H 绿云 + 1H 上破 4H 压力线）接入既有 `live-tl4h` 模拟盘引擎与策略小册，同时排查运行满月的前向模拟盘为何出现高比例非加密合约成交与账面盈利幻觉。
- **死胡同**：
  1. **只看模拟盘累计现金净值，不看 `refills` 补仓与标的构成**：`live-allin3` 表面余额 `2,921U`，实则中途爆仓重充过 `1,000U`（`stakes=2`），18 笔无杠杆均值 `-0.87%`；根因是 OKX `/api/v5/public/instruments?instType=SWAP` 的 543 个 USDT 永续中包含 `instCategory="3"` 股票/未上市股权 245 个、`instCategory="4"` 商品 9 个及稳定币对，`live-wick6x3` / `live-cloud-v17` 近三分之二成交落在非加密合约上，`live-allin3` 混入的 5 笔美股合约亏 `-26.32%`（纯加密 13 笔实为 `+10.59%`）。
  2. **把 `B3` 直接当作“`L3` + 72h 报警窗”复用 `L3` 的入场函数**：核查原回测 `all_signal_trades_with_funding.parquet` 发现，769 笔 `B3` 中有 164 笔（21.3%）在突破瞬间本币 `1H EMA20 <= EMA50`（急跌坑底刚反转），且原始止损距离分布在 `1.07%–24.73%`；若直接套用 `L3` 的 `own_1h_bull` 硬门槛与 `6.5%` 止损截断，会漏掉超两成核心反转单并扭曲等风险仓位。
  3. **在回测小册 `meta.source` 写组合描述字符串**：`reclaim-strategy-book.js` 的 `validateDayPage()` 强校验 `isTl4hTrack(track)` 的当日结算分页 `source === 'OKX'`，写成 `"Binance / OKX"` 会在点击日历单日明细时直接抛错。
- **有效路径**：
  1. 独立实现 `_ingest_b3_signals()`：保留原始 `prebreak_low`（仅校验 `1%–25%` 边界不截断，靠 `1.2%` 等风险公式自动调节名义仓位），入场不强制本币 1H 绿云，同小时按 24h 成交额降序录取并施加滚动 24h `<=2` 笔限流，按 Owner 口径仅排除稳定币集合与 `BTC-USDT-SWAP`；同时按突破事件键聚合 `combo / l3 / b3` 决策，保证同一次突破只发 1 条合并通知。
  2. 策略小册导出独立冻结账本 `booklet_b3_ledger.json.gz`（不覆盖既有 `combo/l3` 账本），复算精确对齐原实验 `209` 笔、`2,030.81U`，保持 `meta.source = "OKX"` 并将跨所口径差异写入 `limitation`。
- **通用规则**：
  1. 审计 OKX 前向模拟盘时，第一步先按 `instCategory`（`1`=加密、`3`=股权、`4`=商品）、稳定币集合及 `refills` 补仓表拆解单笔无杠杆收益，再评判模型或规则是否失效。
  2. 在同族模拟引擎上新增变体策略时，必须打开原实验成交表逐列核对过滤列、止损边界与前端 `validate*` 函数的字面量枚举契约，严禁凭策略简称想当然复用兄弟分支过滤。
- **牵连**：`yoyo/monitor/trendline_l3s1_paper.py`、`yoyo/monitor/strategy_live_tl4h.py`、`yoyo/monitor/static/reclaim-strategy-book.js`、`experiments/active/exp-breadth-alarm-then-1h-break-long-20261126-v1/`。
