# 龙头回踩单会改变后续空位，不能只累加它自己的盈亏

- **问题**　最近半年的小时图出现 380 条 M4-B 原生提示，102 条完成回踩后突破，12 条在复核时位列前二，只有 PIPPIN 满足量能条件。这笔在原 V3 账户净赚 2.13 U，但它占位后省去一笔 SOL 亏损，同时新增了 TRX 和 UNI，期末比原来少 1.67 U。另一窗口中的 PIPPIN 为重叠事件。V4 两种模式均无增量成交。
- **通用规则**　保存每个观察时刻的成交量与复核排名。遇到周前锚点，平移相对时间并按真实时间核验高点。相同起点、相同条款复用已有成交与匹配对照，按所有订单当时能使用的仓位逐次重算。分开记录新增订单、挤掉的原订单和间接新增的订单。

[信号](../../experiments/active/exp-spike-hour-leader-okx26-20261219-v1/okx26-hour-leader.json.gz)与[成交](../../experiments/active/exp-spike-hour-leader-okx26-20261219-v1/okx26-hour-leader-capital.json.gz)分别由[小时图追踪](../../yoyo/research_workspace/spike_goal/hour_leader.py)和[账户复算](../../yoyo/research_workspace/spike_goal/hour_leader_capital.py)生成。两个较早窗口与既有交易台匹配 146 次 V3 首次观察，43 次后续复核一致。
