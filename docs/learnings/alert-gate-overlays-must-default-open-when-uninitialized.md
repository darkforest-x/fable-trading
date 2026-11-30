# 跨多账本的统一报警门控在未建库时必须保持原默认放行且重开截断水位

- **问题**：后台存在 7 套各自拥有独立 SQLite 账本与防重发状态的报警源（周一 1.618、月首周 1.618、全市场插针共振、4H 趋势线、12H 云带及多路模拟盘通知），需要统一纳管开关与周期参数，同时不破坏任何存量离线单元测试或引发历史补发。
- **死胡同**：
  1. 若强行将 7 个模块的 outbox 合并重构进单一大表，会破坏各模块原有的幂等去重键、90 秒新鲜度门控及重启恢复语义。
  2. 若门控层默认返回缩窄后的新参数（例如将 `tl4h_touch` 默认周期缩为 `["1H"]`），任何在 `tmp_path` 直接实例化单模块而不启动 `AlertRulesService` 的既有单测（如 5m 触达通知测试）都会因参数收窄而静默拦截失败。
- **有效路径**：
  1. 保持各生产者原生账本不变，新增轻量级只读门控层 `alert-rules.sqlite3`；当数据库文件不存在时，`read_rule_state` 返回 `None` 并 100% 回退到各模块原始默认行为，使 176 个既有监控单测零改动通过。
  2. 规则从关闭切换为开启时，强制将 `activated_ms` 推进至当前校准时钟，任何 `event_ms <= activated_ms` 的已收盘信号一律拦截，杜绝开关重开瞬间的历史消息轰炸。
- **通用规则**：为已有独立持久化账本的多路实时流加装统一控制面时，控制面查询必须具备「库不存在即透明直通（pass-through）」与「重开推进 `activated_ms` 水位线」两个不变量。
- **牵连**：`yoyo/monitor/alert_rules.py`、`yoyo/monitor/fanshen_alerts.py`、`yoyo/monitor/trendline_break_feed.py`、`yoyo/monitor/cloud_signals.py`、`yoyo/monitor/monday_fib.py`。
