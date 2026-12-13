# Spike 项目章程

个人交易、策略研究和前向模拟共用数据，各自验收。模型研究关注双均线密集启动的因果识别与扣费后价值。进度看 [HANDOFF.md](../HANDOFF.md)，权限看 [AGENTS.md](../AGENTS.md) 与 [CLAUDE.md](../CLAUDE.md)，阶段看 [ROADMAP.md](../ROADMAP.md)。

## 文件归属

| 用途 | 位置 |
|---|---|
| 共享语义与数据 | `yoyo/contracts/` 定义成本、障碍、历史分界、形态、候选、冻结模型和产物。`yoyo/data/` 读行情、计算指标与检查可用性 |
| 检测、判断、回测、执行 | `yoyo/layers/` 的 L1–L4 只经契约和数据协作。评估在 `yoyo/evaluation/` |
| 研究编排与版本 | `yoyo/research_workspace/`、`yoyo/artifacts/` |
| 行情、提醒、模拟、网页、原生端 | `yoyo/monitor/`、`yoyo/monitor/static/`、`yoyo/discipline_app/native/` |
| 脚本与审核 | `scripts/`、`tools/review/`、`datasets/annotations/`、`datasets/manifests/` |
| 历史与大文件 | `experiments/historical/`、`archive/consolidated/`，大文件不进 Git |

工作台按数据、特征与标签、模型、策略、评估、前向运行组织。YOLO、VLM、LightGBM 仅按契约组合。模型中心只读元数据，不加载权重。允许保存未接通的计划，运行先验证适配器，不能跳过选定模型或因子、用实时数据替代历史输入。固化流程版本与摘要，保留旧结果和退出协议。

## 实验

1. 在 [实验登记](../experiments/registry.yaml) 写问题、唯一变量与 `active`，建立 `experiments/active/<experiment_id>/`。
2. 先提交 builder 和测试再构建，核对版本、输入、环境和生成时间。小型产物登记到[产物表](../artifacts/registry.yaml)，再提交。早于生成器入库的结果须重新核实复现性。
3. 按[研究规范](rules/research.md)评估，保留证据与失败，回填 result 和 accepted / rejected / inconclusive / superseded。仅明确要求的实验报告进 `analysis/pXX_*.md`。旧报告与经验只读。

## 个人交易

`#manual` 与 `/api/research/manual` 只记录本人输入。本人在交易所执行，工作区不连账户、不开单。本人交易、练习、自动模拟分开统计。

- 原则按心态、市场、入场、风险、退出分类，保留版本和待沉淀、遵守、归档状态。草稿不自动保存或启用。打法与盘前计划可选，历史参数需本人选择。`ready` 只表示字段齐全。
- 准备时选合约、方向、周期及交易身份，逐项核对所有生效原则。后端同一事务检查版本并保存快照，再提供 OKX 入口。准备不计成交。机会卡关联当时规则、市场背景、标的、条件、时间和预算。
- 成交后冻结原计划与引用，只追加管理、平仓、账单与复盘。事后补录单标，保留超预算、放弃与失败。遵守规则和盈亏分别评价。复盘可转带来源的草稿或待验假设，由本人决定启用。
- USDT 线性永续按基础币计量。初始风险为入场到原止损距离乘数量，不含费用、资金费与跳空。缺初始止损不算 R，账单净收益缺失记未知。加减仓和部分成交按最终归集与备注留痕。
