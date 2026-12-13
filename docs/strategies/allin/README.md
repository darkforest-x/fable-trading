# live-allin3 · track7060

触价时用该 5m 开始前已收盘的数据评分，`live_scores` / `pre_touch` ≥0.6。对侧 1.618 止盈，60m 确认，确认前 30% 保护。独立 1000U，单槽整份保证金 3 倍，满仓记 busy 影子行。不参与[原八户](../monday-fib/README.md)补记。

[账本](../../../yoyo/monitor/monday_reclaim_paper.py)平仓后权益严格低于 100U 时余款按损失处理，重置到 1000U，`stakes` 加一。页面倍数分母为 `1000 × stakes`，复核实际补资用 `equity_after - equity_before`，不计作利润。

[小册](../../../yoyo/monitor/strategy_live_allin3.py)来自 `exp-pretouch-booklet-20261031-v1` 的 `allin3-A_rest_causal`，422 笔。41.7 万 U 是 2026 年，2023–2026 全程 40.68 万 U，末笔 12.75 万 U 为期末结算。maker 2bp、taker 5bp、非目标退出滑点 10bp 已计。Binance 双 OHLC/MAE 与 OKX 前向路径分开。
