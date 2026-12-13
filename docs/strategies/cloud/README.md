# 云带 · live-cloud-v17

[模拟账本](../../../yoyo/monitor/cloud_inverse_account.py)的 `RULE` 与 [runner](../../../yoyo/monitor/cloud_inverse_runner.py) 定义该版本。只读新观察到的非历史 V1.7 事件。按 ETH/BTC 30 天反向环境、同一确认边界的 90 天可排名集合和已完成 12H ATR 排序核对准入。分开信号时刻、首次看见和真实公开报价时间，不注入旧单。

- 1000U、9 槽、1.5 倍，单小时单标的名义敞口有上限。入场分钟与后续保护分开，固定信号止损、12H 云带反向、首 12h 的 2R 分批与余仓目标按 `RULE` 执行。maker 2bp、taker 5bp，原版未计资金费。
- 账本 `live-cloud-v17-paper.sqlite3` 中按 `position_id` 汇总 legs / fills，`account_marks` 区分已实现损益与持仓浮动，核对最新盯市时刻。[历史回放](../../../yoyo/monitor/strategy_live_cloud.py)与[冻结曲线](../../../yoyo/monitor/static/strategy-booklet/live-cloud-v17-history.json)单独展示。
