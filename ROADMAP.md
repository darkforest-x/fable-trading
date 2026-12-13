# 模型阶段与准入

进度查 [HANDOFF](HANDOFF.md)，授权查 [AGENTS](AGENTS.md)。逐阶段通过。P0/P1 通过前禁止新 YOLO、Onset、LightGBM 训练，多周期扩展、强化学习、仓位优化、执行层重构、promote 和实盘替换。个人记录、独立研究与指定模拟只按已有授权进行。

| 阶段 | 通过条件 |
|---|---|
| P0 形态定义 | 盲重复审核的 κ 和一致率有数字，第二人能复现核心边界。制图阶段物理隔离未来信息。不能从框在图上的位置推断标注者看过未来 |
| P1 金标 | 逐框可追到原 Label Studio 坐标和 Owner 方向裁决。DIRECT 抽检错误率有数字，零样本不合格。正负样本除标签外同分布，或按来源分报。全样本 `visible_end_at <= decision_at` |
| P2 因果启动 | 起点须有人工依据，不能由框右边推断。通过 Future Mutation Test，报告 delay 3/4/5 首次命中，precision 优先 |
| P3 经济判断 | top-decile 扣 0.2% 往返成本后净收益为正、置换 p < 0.01、跑赢匹配随机对照，三项缺一不可。AUC 仅参考 |
| P4 前向 | 100 笔新鲜前向裁决，剔除事后检出，三道新鲜度门同值 |
| P5 执行 | 只加载已获批 promote 的冻结 bundle，真金操作逐次授权 |

[形态契约](yoyo/contracts/pattern.py)还要求锚点在窗内，不以后来涨跌判定形态。候选不算金标，训练资格需要人工来源。[经济门](yoyo/evaluation/economic_gates.py)的对照参数必填。P3 固定成本只用于该门，新回测按[实际成交费率](docs/rules/research.md)计。
