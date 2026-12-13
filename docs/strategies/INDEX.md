# 策略档案入口

按信号来源选择档案。先核对[版本](../rules/strategy.md)、[模拟口径](../rules/paper-trading.md)与[准入](../../ROADMAP.md)。版本定义、已登记实验、历史小册、前向账本各自保留。下表不表示当前有成交、已验证或获准实盘。运行状态查 [HANDOFF](../../HANDOFF.md) 指向的服务。

| 账户或研究 | 档案 | 核对重点 |
|---|---|---|
| 60、5、v3、v3add、spike、v3lock、allin3、v3add20 | [原八账户](monday-fib/README.md) | 触价收盘评分与补记成交 |
| live-allin3、allin3 | [触价前评分](allin/README.md) | 评分基准、独立本金、补资 |
| live-wick6x3、live-wick3x3、live-wick6x3hi、live-wick3x3far、live-wick6x3mid | [插针](wick/README.md) | 同源信号配对、收回比例和止盈位置 |
| live-breadth、breadth-ema20 | [市场宽度](breadth/README.md) | SOL 资金与影子对照、独立 BTC/ALT 分账 |
| live-cloud-v17 | [云带](cloud/README.md) | 观察时点、成交分腿和持仓盯市 |
| live-tl4h-combo、live-tl4h-l3、live-tl4h-b3、R1/R2 研究 | [趋势线](trendline/README.md) | 同源多头、报警与 4H 过滤 |
| Playbook M1 | [供需区](playbook-m1/README.md) | 结构确认、盘中触区、收盘确认分开 |

新增版本时，在对应族补时点、适用范围、差异、配置或实现、实验 ID 与可核对的账本入口。无现成档案时按源代码和实验登记查证，不按相似名称推断。用 [策略回放](../../yoyo/monitor/strategy_backtest.py) 和 [前向账本桥接](../../yoyo/monitor/strategy_paper_bridge.py) 区分数据来源。
