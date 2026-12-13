# 市场宽度

## live-breadth

同一 UTC 5m 内 31–62 个 OKX 币首次触及周一下轨 1.618，此后 30 分钟无新币触及。按 1m 开盘买入，6 天后按 1m 开盘平仓。1000U，SOL 1 倍全仓，BTC/ETH 等额影子行不计资。持仓期间新信号记 busy。每边 taker 5bp，不计滑点和资金费。

[实现](../../../yoyo/monitor/breadth_paper.py)只读 monday-fib 触价库，只写 `breadth-paper.sqlite3`。`/api/breadth-paper`。TG/Bark 开平各一次，结果不明不重发。

[小册](../../../yoyo/monitor/strategy_live_breadth.py)来自 `exp-monday-breadth-six-day-excursions-20261108-v1`。币安 50–99 档仅 13 次，事后选择。按短重叠期比值 0.63 换算的 OKX 阈值未经验证。`exp-monday-breadth-drop-control-20261108-v1` 与事后增加趋势匹配的 v2 分开，后者仅 SOL 区间高于零。

## breadth-ema20

[独立账户](../../../yoyo/monitor/breadth_ema20_account.py) `breadth-ema20-paper.sqlite3`，BTC 与 ALT 各 500U，不再平衡。5m 事件收盘与下一根开盘分开。BTC 同时点 case 优先，ordinary 取已完成 4h EMA20，最长 144h。ALT 合格篮子等权，间隔至少 24h，持有 6h。查 `RULE` 的止盈、止损及资金费缺口处理。来源 `exp-monday-breadth-extension-20261108-v1`。
