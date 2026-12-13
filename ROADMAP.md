# Spike 阶段与准入

进度与待办查 [HANDOFF](HANDOFF.md)。[核心纪律](AGENTS.md)和 Owner 的明确授权决定可做的动作。保留 [PROJECT_PLAN](PROJECT_PLAN.md) 里的历史路线与多变量授权，授权只适用于当时指定范围。

## 各工作方向怎样验收

| 方向 | 可核对的交付条件 | 不能据此推导 |
|---|---|---|
| 行情与存储 | 来源、交易品类、覆盖期、时区、连续性与缺口已核对，原路径能实际读取 | 不代表交易信号有效 |
| 技术分析与客户端 | 指标输入和决策时间可复核，回放无未来，目标平台已验收 | 图上标注不等于成交 |
| 个人交易 | 准备、实际成交、账单和复盘各自留有时间与版本，练习分开 | 不继承模型或策略收益 |
| 规则策略研究 | 单变量、按时间评估、成本、匹配对照、风险和失败记录齐全 | 事后切片不自动晋级 |
| 已授权前向模拟 | 原规则独立记账，核对同源事件、实际计资、补资和盯市，按版本积累证据 | 模拟账户及 `live-` 名称不授予真实下单权 |
| 模型与执行 | 下列 P0–P5 顺序验收，前一阶段通过后才考虑下一阶段 | 代码存在、历史结果、模拟获准均不能代替阶段门 |

以上区分业务交付与模型阶段，不新增任何训练、仓位、执行、部署或实盘授权。专项规则从[核心任务表](AGENTS.md)进入。

## 准入限制

**模型路线只允许继续 P0 / P1。** 在两者通过前禁止：

```
新 YOLO 训练 · 新 Onset 模型训练 · 新 LightGBM 训练 · 多周期扩展
强化学习 · 仓位优化 · 执行层重构 · 模型 promote · 实盘替换
```

新实验一律进 `experiments/active/<experiment_id>/` 并注册到
`experiments/registry.yaml`，**不开新仓**（`yoyo-eth-v2` / `yolo-new` / `fable-next` 一律不建）。

其他业务已有的独立记录、研究和指定模拟仍按各自授权范围进行。不能以拆分业务线绕开上述限制。新的冲突需 Owner 裁决。

## P0 — 语义稳定性

Owner 对"完美平台/启动形态"的定义，以及重复标注下的自身一致性。

门：
- 盲重复审核的 κ 与重复一致率有数字
- 核心边界（core start/end）的定义能被第二个人复现
- 未来信息在图片生成阶段物理隔离（不是 CSS 隐藏）

**为什么先做这个**：标签的可学习性从未在盘口条件下验证过。
`datasets/label_live_tip_1000/`（1000 张右缘=tip、无后文的窗口）的历史准备记录见原交接，现状需查标注清单，
在有独立标注证据之前，"模型学不会"和"信息不在因果窗里"无法区分。

（2026-08-30 撤回：此处原先引用的 499/2 「画在盘口」统计已删除。那个指标算的是
框落在 200 根固定渲染窗内的位置，不是标注者是否使用了未来信息——形态出现在图中段
就必然算出「右边还有 97 根」，与判断过程无关。结论不成立，勿再引用。）

## P1 — Gold Dataset

门：
- 每个样本可逐框追溯到原 Label Studio 坐标 + owner 方向裁决
- DIRECT 抽检错误率**有数字**（原 fixed W10 记录：DIRECT=0，
  所以 `training_eligible=false`，见 `experiments/historical/yoyo_trading/`）
- 正负样本在"除标签之外的一切维度"上同分布，或按 source 分层各报一次
- `visible_end_at <= decision_at` 全样本通过（`yoyo/contracts/pattern.py`）

## P2 — L1 Causal Onset

门：
- 因果 onset 有人给的 warrant，不是从框右边界推的
  （`yoyo/contracts/pattern.py` 规则 4）
- Future Mutation Test 通过
- 报告 delay 3/4/5 的首次命中，precision 优先

## P3 — L2 Economic Judgment

门（三项全要，缺一即否）：
- top-decile 扣 0.2% 往返成本后净收益 > 0
- 置换检验 p < 0.01
- **跑赢匹配随机对照**（同币 × 同时间桶 × 同波动桶 × 同 horizon × 同成本）

由 [economic_gates.py](yoyo/evaluation/economic_gates.py) 执行。该固定验收成本只用于此门。日常交易回测按[逐成交费率](docs/rules/backtesting.md)计费。AUC 是参考量，不是成功标准。

## P4 — Paper Forward

门：前向 100 笔新鲜裁决；事后检出剔除；新鲜度三门同值。

## P5 — Execution

门：只加载已 promote 的冻结 bundle；真金操作逐次 owner 授权。
