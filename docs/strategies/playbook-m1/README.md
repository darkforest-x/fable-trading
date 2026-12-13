# Playbook · M1 供需区

[桌面检测](../../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift)、盘中提醒和历史研究分别核对。M1-C 需求区做多、M1-D 供给区做空。先核对纽约周一区间、1H 2/2 摆点可见时刻与结构突破确认，再看后续回踩。

| 观察层次 | 定义与证据 |
|---|---|
| 区域提醒 | `playbook-v3-alerts.sqlite3` 的 `pending_zones`，确认后看 12h 观察窗、失效和实时触区。提醒不代表入场、成交或收益。 |
| 初版研究 | `exp-playbook-m1-swing-msb-sd-20261206-v1` 的边界、深回撤挂单和不同退出分开统计，保留失败结果。 |
| 右侧确认研究 | `exp-playbook-m1-retest-refinement-20261206-v2` 中 `R15m_deep_reject_12h` 要求 12h 内深入外侧供需区至少 30%，完成 UTC 15m 方向拒绝收盘并回区间。不能按首次盘中触及价补记。 |

以上 12 月研究为工作区线索，核对本地登记、配置及原始表格后再引用。分开全市场、TOP20、FVG 等切片与独立交易、资金账户。改进版有事后选择，样本内外分开，不能由图表雷达或回测结果推出生产准入。
