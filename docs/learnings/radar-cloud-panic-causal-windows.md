# 云带回踩与市场二探须分开记录结构时间和决策时间

- **问题**：同一趋势的连续触云可能被重复计数，BTC 二探的摆低位置也早于可确认时刻。
- **死胡同**：逐根计算触云会把一次持续回踩算成多次。把摆低所在 K 当作决策 K 会提前使用右侧确认数据。仅比 BTC 少跌也无法证明个币形成更高低点。
- **有效路径**：按连续触区合并访问，趋势失效后重置次数。BTC 摆低等待右侧两根收盘，再用两段同窗的个币最低价分组。市场分位仅作描述，随机对照与成交时钟独立核验。
- **通用规则**：先固定因果事件和分组，再附加未来收益。并发币种按周聚类，同一市场事件按事件等权，保留覆盖和未匹配数。
- **牵连**：[研究实现](../../yoyo/research_workspace/radar_cloud_panic.py)、[统计实现](../../yoyo/research_workspace/radar_cloud_panic_stats.py)、[M3 配置](../../experiments/active/exp-m3-cloud-contacts-okx-20261215-v1/config.json)、[M4 配置](../../experiments/active/exp-m4-panic-strength-okx-20261215-v1/config.json)。
