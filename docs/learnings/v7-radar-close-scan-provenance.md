# V7 雷达要在单币首次返回时记录发现时间，重扫只更新行情与状态

- **问题**：5m 雷达一次回看 24 小时，旧记录只保留 K 线开盘时间和整轮扫描结束时间。列表按结果排序时，较早达标的信号会排在较新止损的信号前面。
- **通用规则**：分开核对触发 K 的开盘、确认收盘、单币首次检出和整轮扫描结束。用同一信号跨轮次、跨重启复查，发现时间和来源应保持不变。再用较新的止损和较早的达标记录检查排序。

[工作区](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/WorkspaceStore.swift)按五分钟边界调度，独立于当前侧栏。每个币返回时合并并保存新记录。比如 10:00 开盘、10:05 确认，10:05 这一轮在 10:05:09 首次检出，才标记实时。手动、启动、唤醒补回、后续轮次发现和跨过下一收盘才收到的结果均标记补扫。缺少确认 K 时重取一次，仍缺失则保留旧记录并提示缺失。

[历史合并](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookV7MarketScanner.swift)保留旧版缺失的首次发现时间，待确认观察与已触发信号分开处理。同一周期按触发时间倒序，同刻按稳定编号排序。[原生测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/PlaybookV7Tests.swift)覆盖旧数据、跨轮次、归档、切换周期和窄侧栏。首次检出只证明本机扫描器当时获得了信号，[可成交报价仍需另行取证](v7-radar-first-visible-quote.md)。
