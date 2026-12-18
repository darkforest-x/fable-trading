# 小时图能减少 M3 的时钟错位，仍须逐笔核对回踩量与持仓占用

- **问题**　最近半年原生小时雷达的 1,697 条 M3 提示里，287 条触及云带与颈线，3 条走到独立回踩。SUI、PIPPIN、NIGHT 的回踩相对量分别为 11.52、2.33、2.78，都没有缩量。三段交易账本中仅早期的 AAVE 空单达到条件，按下一次五分钟报价独立模拟为负 1.088 R。两组对照为负 1.087 和正 0.425 R。原账户与两个对照都因满仓没有实际接入。
- **通用规则**　按资产、方向、锚点、突破与首次可见时刻匹配雷达和图表标注。匹配到的轨迹逐阶段核对，两侧独有的事件保留，不允许用较晚出现的图表标注追溯下单。独立订单、账户实际接入及被挤掉的交易分开记账。

[追踪](../../yoyo/research_workspace/spike_goal/hour_cloud.py)复核两段历史中 598 和 641 条同时可见的 V3 观察。[信号](../../experiments/active/exp-spike-hour-cloud-okx26-20261219-v1/okx26-hour-cloud.json.gz)保留两种来源的差集，1,501 条跨窗口轨迹一致。[成交复算](../../yoyo/research_workspace/spike_goal/hour_cloud_capital.py)和[回执](../../experiments/active/exp-spike-hour-cloud-okx26-20261219-v1/okx26-hour-cloud-capital.json.gz)仅追加一组新合同，其他时段及版本沿用原账本。
