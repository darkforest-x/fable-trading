# 5 分钟画面与 15 分钟画面上的 M1 有时来自同一组 K 线

- **问题**　ETH 两张截图的 M1-A 评分、回踩和 TP 一致。若按画面匹配两个周期，同一份 15 分钟判型可能被重复计数。历史标注还可能掩盖首次出现的时间和形态。
- **通用规则**　先核对图表周期和引擎实际使用的周期，再按首次可见时间配对。只在两个时钟均独立、同一纽约周、同合约、同型、同方向、扫损极值与所在 15 分钟区间一致时认作本次共振。下单只认第二个时钟可见之后的报价。

## 如何核对

[ChartTabState.swift](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/ChartTabState.swift#L1405) 在常规 5 分钟周一区间图上优先将辅助 15 分钟 K 线交给 V3，再回退到 1H，最后才是主图。两个页面独立调用引擎，可能以相同输入给出相同结论。[历史对照桥](../../yoyo/research_workspace/spike_goal/radar/week_five.swift.inc) 同时核对辅助 15 分钟路径和独立 5 分钟路径。独立路径使用真实 5 分钟结构和回踩。原研究归档对过 6,157 个辅助观察值，本轮固定原覆盖的两个半年，排除额外重叠窗口和 BTC 交易。

[历史配对](../../experiments/active/exp-spike-m1-five-fifteen-okx26-20261223-v1/summary.json) 用原订单对应的 NautilusTrader 回执和随机对照。两端同时确认按 15 分钟回执，核验双方成交价及退出。所有 812 个配对都核验了独立 5 分钟的扫损价、首次计划价及收盘价。191 段使用本地 OKX 数据，621 段由 OKX 历史接口在内存中补齐。直接评估的时钟可到批次的 until，不能套用 15 分钟最后一根收盘时间。沿用两份父实验的相同缺口。三触分组允许重叠，不累加。15 分钟首次三触的 M1-B 有 159 次 5 分钟先确认、2 次同时确认，因而起筛选作用，未提前入场。

## ETH 截图复核

[单独复核](../../experiments/active/exp-spike-m1-five-fifteen-okx26-20261223-v1/eth_case.json) 截到北京时间 2026-12-23 12:40。15 分钟首次触发时尚未回到 1,457.12，独立 5 分钟后来确认时已回抽至 1,455.53，守住 1,444。按首见截点，同一事件只满足 5 分钟三触。截图这周在收益窗口外。对应的事后分组从 pairs.csv 保留 M1-A、15m先确认、5m首次三触为是且15m首次三触为否的 9 行，即 eth_like.csv。只有 8 个纽约周，不能外推。

从仓库根运行 `.venv/bin/python -m yoyo.research_workspace.spike_goal.m1_five_fifteen` 复现历史统计。使用 `.venv/bin/python -m yoyo.research_workspace.spike_goal.m1_five_example` 单独核验截图。后者以固定时间读取 OKX 的 ETH、BTC 历史，用已核对哈希的原生桥逐次截断，保留首见时间与报价，不进入收益样本。
