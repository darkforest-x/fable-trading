# 把滚动窗口的候选上界和真实获配账户分开核对

- **问题**　12 月 17 日 ETH 有 V3 M2-A 独立计划，双边账户没有接到。单边 H1 模型在北京时间 10 时确认收盘 1392.50，已过中轴 1386.28，标记 PastMid，入场时间为空。14 时出现的 V3 计划即使独立达到目标，也不能用来回填双边账户的收益。
- **通用规则**　滚动时先冻结已验证的账户及配对时钟，补齐其余合约的新资金费，逐笔复用重叠期相同成交。全池只估算可选组合的宽松上界，并用已知账户核对。候选、实际获配和事后挑选上界各自说明分母。

[程序](../../yoyo/research_workspace/spike_goal/recent_occupied.py)沿用 33 张原账户计划和各自对照，另复用 1147 张重叠计划并补算 154 张新计划。[原始结果](../../experiments/active/exp-spike-recent-occupied-okx26-20261219-v1/okx26-recent-occupied.json.gz)中 1334 个候选只有 1320 个具有完整的两组时间匹配。原持仓约束下上界从同时刻限制的 130169.21 收紧到不超过 13847.11 U。原生 ETH 状态另见 [H1 回归用例](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/PlaybookV4EngineTests.swift#L347)。
