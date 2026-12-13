# 市场宽度 · 两本账

## 全市场下轨宽度信号接入 live-breadth 模拟账户（owner，2026-11-08）

- Owner 2026-11-08 同意“SOL 为主、BTC/ETH 作对照”前向观察：`live-breadth`（`yoyo/monitor/breadth_paper.py`，独立库 `breadth-paper.sqlite3`，API `/api/breadth-paper`），1000U 起步，不注入历史收益。规则：同一根 UTC 5 分钟 K 里 31–62 个 OKX 币首次碰周一下轨 1.618，之后 30 分钟无新币碰下轨，按 OKX 1m 开盘价买入，6 天后按 1m 开盘价平仓；SOL 1 倍全仓计资金，BTC/ETH 同额影子行不动资金；持有期间的新信号记为 busy；taker 5bp/边，不计滑点和资金费。
- 研究来源：`exp-monday-breadth-six-day-excursions-20261108-v1`（币安 50–99 币、零新增，13 次，看结果后挑出的档位）；对照 `exp-monday-breadth-drop-control-20261108-v1`（预登记，三币都过）与 `-v2`（事后加 30 天趋势匹配，只剩 SOL +9.35pp 区间在 0 以上）。31–62 是币安 50–99 × 0.63 的近似换算（10-19~27 两边重叠周，OKX/币安每根计数比约 0.63，大根样本少），不是验证过的阈值。
- 只读 monday-fib 触价库。TG/Bark 开仓一次、平仓一次，结果不明不重发。禁止写其他账户。此后[页面](../../../yoyo/monitor/static/monday-reclaim-paper.js)已含该账户，查 [SOL 账本实现](../../../yoyo/monitor/breadth_paper.py) 与 [历史小册](../../../yoyo/monitor/strategy_live_breadth.py)。阈值源于很少的重叠样本，不能宣称已验证。

## breadth-ema20

独立的 [BTC/ALT 账户](../../../yoyo/monitor/breadth_ema20_account.py)使用 `breadth-ema20-paper.sqlite3`，研究入口 `exp-monday-breadth-extension-20261108-v1`。BTC 与 ALT 各 500U，独立分账，不再平衡。UTC 5m 事件收盘与下一根开盘分开。BTC 同时点 case 优先于 ordinary，ordinary 取已完成 4h EMA20，最长 144h；ALT 按原合格篮子等权，间隔至少 24h，持有 6h。case 的止盈、止损、优先级和资金费缺口处理查 `RULE`。不能沿用 SOL 的无资金费口径。
