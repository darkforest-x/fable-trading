# 策略索引

| 账户或研究 | 定义 |
|---|---|
| 60m、5m、v3、v3add、spike、v3lock、allin3、v3add20 | [周一触价收盘](monday-fib/README.md) |
| live-allin3 | [触价前评分](allin/README.md) |
| live-wick6x3、live-wick3x3、live-wick6x3hi、live-wick3x3far、live-wick6x3mid | [插针收盘](wick/README.md) |
| live-breadth、breadth-ema20 | [宽度](breadth/README.md) |
| live-cloud-v17 | [云带](cloud/README.md) |
| live-tl4h-combo、live-tl4h-l3、live-tl4h-b3、R1/R2 | [趋势线](trendline/README.md) |
| Playbook M1 | [供需区](playbook-m1/README.md) |

[历史回放](../../yoyo/monitor/strategy_backtest.py)与[前向账本](../../yoyo/monitor/strategy_paper_bridge.py)分开。新增版本注明决策时点、差异、配置与实验 ID。通知和计资见[模拟规则](../rules/paper-trading.md)。
