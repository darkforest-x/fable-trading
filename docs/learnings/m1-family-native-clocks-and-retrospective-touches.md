# M1 对照要分开结构收盘、首次回踩和周末图上的极值

- **问题**：同一轮扫损切到 1H 后，原生图可能看不到 15 分钟已经发出的回踩。用周末的回踩位置和 TP 选图，还会改变三触的样本。
- **通用规则**：先核对同币、同纽约周、同方向、同一小时的扫损原价，再核对型号。首见重播只用当时已收盘的结构 K 线和回踩 K 线。历史标记只决定图集归属，成交收益始终关联原始首见回执。

## 怎么查

1. 固定纽约周一全天高低。1H 只推进到最后一根完整小时，回踩每 15 分钟更新。按各自的截止时间截断 4H 趋势线输入。导出副本移除双向最近三波的显示限制，不改客户端。对照首次参考价、确认时间、评分和扫损原价，本轮 3,789 条一致。
2. 多头首次定低后有独立的下扫，MSB 收盘后回踩 K 线的最低价满足「扫低价 < 回踩低 ≤ 周一低」。空头反向。MSB 时间是收盘，回踩时间是开盘，可以相等。连续几根停在同一区域仍只计一次。另列确认收回边界的子组。
3. 只用 15 分钟首次发信号的回踩判断可见形态。原 320 张中，183 张历史图满足三触，其中 127 张确认时间变化，39 张首次尚未满足。去掉事后 TP 筛选后，首次三触共 290 次，288 笔成交，286 笔有匹配对照。配对的每笔平均净收益为 −0.440%，随机为 −0.464%，按周重采样的净差区间跨零。
4. 周末最后一小时内更新的历史回踩，有时已没有完整的后续小时 K 线。原生目标会回退至早于入场的极值。本轮有 7 条，5 条原标注幅度超过 3%。保留原始时间和标注，图表指标留空，成交回执仍计入。首次入场与历史图 TP 不得混用。
5. 识别漏报时，同一次稍后才报仍算匹配。区分同向换型与彻底无同向标记。用相同样本切到另一周期复核，两个方向的交集均为 923 次。D 型按既有口径另列区间外整理观察组。

## 复现

使用 [固定配置与哈希](../../experiments/active/exp-spike-m1-family-okx26-20261223-v1/summary.json) 对应的代码、原 320 张 macOS 图和两个父实验的回执。在 macOS 仓库根目录运行下列命令，用新目录避免复用旧批次的标签。复查已有统计可直接读取同目录的 `receipts.json.gz` 和 `cohorts.csv`。

```sh
work=$(mktemp -d)
mkdir -p "$work/result"
cp experiments/active/exp-spike-m1-family-okx26-20261223-v1/config.json "$work/result/"
.venv/bin/python -m yoyo.research_workspace.spike_goal.m1a_macos_build "$work/native" --family
.venv/bin/python -m yoyo.research_workspace.spike_goal.m1_family_charts --exe "$work/native/export" --out "$work/charts"
.venv/bin/python -m yoyo.research_workspace.spike_goal.m1_family_summary --root "$work/charts" --out "$work/result"
```

回放沿用 25 个可交易合约已有的历史覆盖。五个合约共缺 65 个批次，不把缺口算成漏报。画图所需的 K 线只在内存内补齐。原图、三触副本与索引按 SHA-256 核验，独立 R 求和不表示资金账户复利。
