# 先查双触候选是否真正占用仓位

- **问题**　OKX26 交易回放的前一个半年，YB 在同根 5 分钟 K 线里触发第二段目标和保护条件。独立机会表有一段顺序不明，两份按信号交易的资金账本都在入场前因已有两仓跳过了该机会。
- **通用规则**　保留独立腿的歧义标志，再用事件键、对照编号和账户分别核对准入情况。若交易当时已被排除且分配只依赖此前状态，改变该笔的后续成交顺序对这个账户的影响为零。新的筛选可能释放槽位，必须重新核对并对实际准入的歧义交易报告敏感性。

[账本](../../experiments/active/exp-spike-m1m4-okx26-capital-20261219-v1/okx26-capital.json.gz)中核对 `periods.preceding.tickets` 与 `accounts.*.skips`，事件键为 `2025-12-22/YB-M1-C-3120`。[回归用例](../../tests/research_workspace/test_spike_goal_expanded.py)同时核对实际资金和独立机会。
