# M1 三触要分清供需区、原箱边和只到 0.618 的回撤

- **问题**　[M1-A 手册](../playbook/data.js#L229)的“紧凑三触”容易让人从结构突破后重新数三次。按整个 M1-A 型号统计，还会把价格没回到需求区的计划算进去。
- **通用规则**　按时间标出原区间边、扫过该边的极值、起扫摆点被收盘突破的时刻、随后回测的价格。前三个触点分别承担定边、偏离、测试供需区的作用。突破是第二触与第三触之间的确认。回测区内的多根 K 可以同属第三触。只在原始决策时刻检查，分开记录触区、回到原边界、拒绝收盘和可成交报价。

[作者原图](../../yoyo/monitor/static/rektproof/images/F0vO32RaIAAtM04.jpg)与[原帖归档](../../yoyo/monitor/static/rektproof/source_manifest.json#L217)给出三步。图中的第三触是一个框。原帖没有要求回测极值必须到达原箱边，也没有规定要在框内独立反弹三次。[桌面检测](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift#L1634)允许 Retest、Deep 和 OTE。前两类实际触区，后者可在区外确认。[区间计算](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift#L1305)允许框伸入箱内。[V4.2](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV4Engine.swift#L113)复用同一检测。主图默认观察窗为 36h，另有区间到期限制。旧的 12h 深回踩研究单独看。

例子取自手册已有的 [BNB 结构多头](../playbook/assets/paths-okx26-v1/M1-A-BNB-1767323100000.png)。2025-12-31 原箱底 857.2，随后扫到 855.3。2026-01-01 22:00 UTC 小时收在 861.6，越过 861.5。回踩低点 858.7 在 855.3 至 860.155 的需求区内，仍高于箱底。1 月 2 日 02:45 的 15m 确认收盘为 860.5，03:00 小时雷达首次可见，03:05 模拟报价 862.1。这三个价不能互换。

## 复核办法

在本仓 `12011dc6f51` 的工作区用 `.venv/bin/python -B` 和 [m1b_earlier.collect](../../yoyo/research_workspace/spike_goal/m1b_earlier.py#L33) 的桥接方法，输入改为 [原始小时观察](../../experiments/active/exp-spike-radar-range-okx26-20261219-v1/okx26-radar.json.gz) 自身的 54 个批次。取 `b2cc2552a046b5f8f58b739dc4477cd8c36ca654` 的 `yoyo/research_workspace/spike_goal/radar/main.swift`，核对原桥接摘要。只在临时观察器的 `rows.append(row)` 前输出已有的 `a.entryLabel`、`a.zoneLow/zoneHigh`、`a.retestExtremePrice/Time` 与 `a.msbPrice`。调用 `radar.compile_native` 和 `radar.scan`，核对生成的 Source.swift、各批输入摘要和到期，再去掉补充字段与原批次逐行比较 `signal_fields`，全部一致。未改模型或重新撮合。

对有 `levels` 的 M1-A/B，按 `(period, event)` 连接[已存计划](../../experiments/active/exp-spike-playbook-paths-okx26-20261221-v1/okx26-playbook-paths.json.gz)，以[两腿原回执](../../experiments/active/exp-spike-radar-range-okx26-20261219-v1/okx26-radar-capital.json.gz)复查每条 `labels` 的毛净值。读取原 OKX 5m，范围从 MSB 收盘到触发 15m 收盘，左含右不含。多头取最低价，空头取最高价。原箱边分别取纽约周一高低点或结构 ID 所指小时高低点。477 条都核对到对应 15m 极值。YB 结构空头 2026-03-26 的 OTE 标注 0.1170，全段最高 0.1173，均未到供给区 0.117365。不能将 OTE 标注当成全段最高价。

2025-12-01 至 2026-12-01 UTC，右端不含，25 个 OKX 永续标的，BTC 仅作参照。缺 65 个币周片段，沿用原观察。下表只复核已有回执，触区为 Retest 加 Deep，回到原边是触区子集。收益按触区计划等名义计算，每笔配两个同币同向、时段、波动、相对障碍与期限匹配的随机对照。保留原 maker 2 bp、taker 5 bp、市价滑点 5 bp、历史资金费与同 K 顺序。按原信号周整体重抽 5000 次，种子 1221。区间为净收益减匹配均值的 95% 百分位区间，单位为百分点。

| 来源 | 原计划 | 触区 | 回到原边 | 触区净胜 | 均毛 | 均净 | 随机均净 | 最差单笔 | 差值区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| V3 M1-A | 261 | 256 | 121 | 110 | −0.468% | −0.651% | −0.342% | −8.28% | [−0.848, +0.221] |
| V4.2 M1-A | 34 | 30 | 3 | 14 | −0.439% | −0.627% | −0.044% | −7.84% | [−1.685, +0.683] |
| V3 M1-B | 139 | 135 | 61 | 77 | +0.478% | +0.315% | +0.181% | −11.50% | [−0.608, +0.915] |
| V4.2 M1-B | 43 | 38 | 7 | 17 | +0.223% | +0.037% | +0.104% | −3.98% | [−1.033, +1.175] |

V3 多头回到箱底 121 笔净均值 −0.632%，随机 −0.407%。仅进框的 135 笔 −0.668%，随机 −0.283%。两个来源同币同刻重叠 3 笔多、4 笔空，分开看。原账户按上表顺序实际选入 66、27、55、31 笔。历史窗口已多次查看，分组只用于解释记录，不能据此认定第三触的独立贡献或新增交易条件。
