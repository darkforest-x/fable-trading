# V1.9 趋势线 · 4H 结构与 1H 触发

[模拟账户实现](../../../yoyo/monitor/trendline_l3s1_paper.py)读取 [突破源](../../../yoyo/monitor/trendline_break_feed.py)。`trendline-l3s1-paper.sqlite3` 与 `/api/trendline-l3s1-paper` 可核对信号与资金单。独立 1000U，6 槽、单槽名义上限 0.75 倍权益、3 倍杠杆。OKX 24h 成交额至少 500 万 U，排除作为基准的 BTC。市价与保护退出 taker 5bp，S1 限价目标 maker 2bp。一个突破事件合并账户状态，TG/Bark 各一次，平仓单独通知，结果不明不重发。

- `live-tl4h-combo`（9360）含 L3 多与 S1 回收空，`live-tl4h-l3`（9460）仅 L3。共享 L3 入场判据，仓位受各自账户约束。单笔风险 1.5%。L3 需 BTC 4H 及本币 1H 绿云，1H 云带或 240h 退出。S1 为 5R 目标、最长 336h。来源 `exp-trendline4h-reclaim-matrix-20261123-v1`、`exp-trendline4h-opt-ablation-20261123-v1`。
- `live-tl4h-b3`（9560，Owner 2026-11-30）只做多。`spike-alerts` 真实下轨报警（`side='lower' AND test=0`）后 72h 内，BTC 4H EMA20 > EMA50，1H 收盘首破 4H 压力线。24h 同币去重，不要求本币 1H 绿云。原始前低止损宽度 1%–25% 不截断。此户另排除稳定币，保留股票与商品永续。同小时成交额优先，滚动 24h 限开 2 笔，单笔风险 1.2%，1H 云带翻红或满 240h 退出。
- B3 来源 `exp-breadth-alarm-then-1h-break-long-20261126-v1` 与 [历史小册](../../../yoyo/monitor/strategy_live_tl4h.py)。保留 Binance/OKX 报警映射差异与样本外周聚类对随机 p=0.252 的限制。`exp-trendline4h-break-retest-20261202-v1` 的 R1/R2 为另项研究，不并入 B3。
