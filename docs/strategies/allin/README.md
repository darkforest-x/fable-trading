# Allin3 · 触价前与原回测复刻

## 触价前策略使用 live- 前缀（owner，2026-11-01）

- Owner 要求将 Claude 的 `allin3 · 触价前评分` 接入前端运行，这类策略名称用 `live-` 开头。已新增 `live-allin3` 独立模拟账户（track7060），只取触价5m开始前已收盘数据评分；原八个账户继续使用原回测触价收盘评分，不能全局替换或改写旧行。
- 新账户从启用时1000U开始，不注入历史收益。策略小册及422笔回测复用 `exp-pretouch-booklet-20261031-v1` 的 `allin3-A_rest_causal`；41.7万U是2026年，2023–2026全程40.68万U，末笔12.75万U为期末结算。历史成本包含maker2bp/taker5bp及非目标退出10bp滑点。
- `live-` 是策略命名，不等于真金准入；当前只运行模拟。历史Binance双OHLC/MAE情景与OKX前向模拟的路径差异须保留说明，真实下单仍遵守逐次授权。

## 核对评分与本金

- 原 `allin3`（5060）沿用[原八户](../monday-fib/README.md)。`live-allin3`（7060）用 `live_scores` 和 `pre_touch`，独立门槛 ≥0.6，触价时记录，不能用后来的显示评分替代。对侧 1.618 为目标，60m 确认，确认前有 30% 保护，整份保证金 3 倍、单槽。占用中保留 busy 影子行。
- 按[账本](../../../yoyo/monitor/monday_reclaim_paper.py)的 `_refill`，平仓后权益严格低于 100U 时余款按损失处理，重置至 1000U，`stakes` 加一。页面倍数分母为 `1000 × stakes`。复核实际账变时另用 `refills.equity_after - equity_before`，不能把重置当盈利。`live-allin3` 的非目标滑点场景已入账，不重复扣。
- [小册](../../../yoyo/monitor/strategy_live_allin3.py)和 `monday-reclaim-paper.sqlite3` 分别对应历史和前向。通知和暂停倍投见[模拟规范](../../rules/paper-trading.md)。
