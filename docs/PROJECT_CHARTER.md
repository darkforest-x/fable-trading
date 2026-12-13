# Spike 项目章程

Spike 服务于个人交易决策、量化策略研究与独立前向验证。业务共用行情、证据与风险管理能力。原双均线假设仍保留，研究能否在密集启动初期因果识别，并在扣除成本后筛选出有交易价值的信号。

## 文档职责与维护

| 入口 | 在这里维护 | 更新时机 |
|---|---|---|
| [HANDOFF.md](../HANDOFF.md) 顶部 | 当前真相、待决问题、下一步与证据入口 | 进度变化 |
| [AGENTS.md](../AGENTS.md) 与 [CLAUDE.md](../CLAUDE.md) | 相同的执行底线与任务索引，专项细则在 `docs/rules/` | 长期纪律变化 |
| [ROADMAP.md](../ROADMAP.md) | 业务验收、阶段门与禁行项 | Owner 改变准入 |
| 本章程 | 仓库结构、契约和一轮实验如何完成 | 工程组织改变 |

[DOC_MAP.md](DOC_MAP.md) 仅提供导航。确认新决定的适用范围后，更新对应权威入口或专项文件。不要把实验结果和临时授权逐条追加到两份入口。旧交接按时间归档，保留当时的证据。单仓、分支、依赖和协作约束见[工程规范](rules/engineering.md)。

## 1. 平台与个人交易

### 通用研究平台（2026-09-24）

业务分为三条并行线：**个人交易系统、策略研究、自动策略验证**。个人交易是长期业务能力，
不依赖自动策略先通过；人工判断本身也需要前向记录与复盘，不能继承模型或指标的回测收益。

工作台按六层组织，原有四层代码继续保留；模型路线只是平台支持的一种研究组合。

| 层 | 共用职责 | 入口与实现 |
|---|---|---|
| 数据 | 行情、图像、标签和事件谱系；本地目录与按需读取 | 数据集；`yoyo/data/` |
| 特征与标签 | 因子定义、特征顺序、方向语义、独立标签与时间边界 | 因子库；L2 feature/label 模块 |
| 模型 | YOLO 形态候选、VLM 结构化观察、LightGBM 数值判断及数值基线 | 模型中心；YOLO / VLM 工作流 |
| 策略 | 选择能力、组合决策、登记入场退出与运行适配器 | 策略库；`yoyo/research_workspace/strategies.py` |
| 评估与回测 | 时间切分、识别指标、原成本、匹配对照与失败证据 | 回测任务；现有 evaluation 与 backtest 模块 |
| 前向运行 | 实际观察时点、模拟成交、运行生命周期与信号观察 | 模拟实盘与信号中心；独立 paper worker |

实验登记、版本、来源与准入贯穿六层。YOLO 和 VLM 并行；LightGBM 可以消费契约匹配的数值特征，
不能因为归入同一模型层就把三者输出视作可互换。`yoyo/contracts/research.py` 定义组合引用，
`yoyo/research_workspace/platform.py` 在层外编排目录与适配器；四层禁止互相 import 的规则保持有效。

体系总览可保存版本化研究流程，关联数据集、因子、模型、策略和实验。保存计划允许尚未接通的组合，
运行必须另过适配器检查：不能忽略用户选择的模型或因子，也不能用实时行情替换用户选择的历史数据。
获准运行时将流程版本及摘要固化到原有回测 / 模拟任务，不修改旧结果，不改成本或退出协议。

模型中心只读目录和受限元数据，保留拒绝、未知语义、缺失工件等状态。工程身份核验不代表模型精度、
盈利能力或生产准入；浏览不加载权重，不自动训练、promote 或切换 ACTIVE。

架构参考：[Qlib 的研究任务组合](https://qlib.readthedocs.io/en/stable/component/workflow.html)、
[MLflow 的模型血缘与版本](https://mlflow.org/docs/latest/ml/model-registry/)、
[LEAN 的策略模块](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/overview)。
复用这些职责划分，当前由本仓已有引擎执行，不引入第二套训练或交易运行环境。

### 个人交易工作区（2026-09-24）

统一前端 `#manual` 与 `/api/research/manual` 按 **交易原则 → 开单 → 记录与复盘** 组织。
它消费同一信号中心和研究知识，由 Owner 看图、判断并在交易所执行；后台仅记录本人输入，
不连接账户、不下单，也不将手工练习混入自动模拟实盘。

- 原则是简短、可持续修订的个人判断，按心态、市场、入场、风险、退出分类，区分待沉淀、正在遵守和归档。
  参考草稿不自动保存或启用。新版本保留旧版本；复盘经验可转成带来源的原则草稿，由本人决定是否启用。
- 开单页选择合约、方向、周期及本人交易/练习，逐条核对全部正在遵守的当前原则。后端在同一事务中检查
  原则版本并保存准备快照，之后提供 OKX 合约页入口。准备本身不代表成交，不要求先写完整打法。
  成交后再登记实际事实。已准备记录绑定交易身份；原则日后变化不改写当时的快照。
- 具体打法与盘前计划保留为辅助入口。旧打法规则版本化，均线启动和 BB 反转提供草稿。
  历史手册里的周期、风险比例和人工退出均需本人选择，
  不作为已经批准的默认值。`ready` 仅表示个人规则字段完整，由本人启用，不是研究盈利或生产资格。
- 盘前写市场背景、观察标的、重点、不做条件、值守时间与自定预算；机会卡关联盘前计划和规则版本。
- 观察与正式计划可以编辑；登记已成交后冻结原计划及引用快照，只追加持仓管理、平仓、收益核对与复盘。
  事后补录单独标记，不能冒充事前记录。记录超预算的实际成交，不阻止保留偏离事实。
- 首版仅记录 USDT 线性永续，数量为基础币数量。初始价格风险 = 入场到原始止损的距离 × 数量，
  不含费用、资金费或跳空。净收益由本人根据实际账单填写；缺失保持未知，初始 SL 缺失不算 R。
  加减仓或部分成交暂不自动核算，以最终归集记录及操作备注留痕。
- 真实交易与手工练习分别统计。复盘区分遵守规则和盈亏结果，失败与放弃机会也保留；
  形成的假设可转入既有实验流程，人工复盘本身不自动授予模型训练或策略生产资格。

## 2. 文件与职责

| 我要做的事 | 放哪 |
|---|---|
| 跨层共享的语义（成本、障碍、holdout、形态、候选） | `yoyo/contracts/` |
| 读 K 线、算指标、连续性/可用性检查 | `yoyo/data/` |
| 检测层：渲染、候选发现、causal onset、数值基线、teacher | `yoyo/layers/l1_detection/` |
| 判断层：特征、标签、训练、冻结工件 | `yoyo/layers/l2_judgment/` |
| 回测 | `yoyo/layers/l3_backtest/` |
| 执行 | `yoyo/layers/l4_execution/` |
| 切分、匹配对照、置换检验、经济门 | `yoyo/evaluation/` |
| 产物登记与血统 | `yoyo/artifacts/` |
| 共用目录、研究组合、模型版本与运行适配 | `yoyo/research_workspace/`；统一前端在 `yoyo/monitor/static/` |
| 一次性实验脚本 | `scripts/`（可复用的提进 `yoyo/`） |
| owner 审核工具 | `tools/review/` |
| 金标行、审核裁决 | `datasets/annotations/` |
| 数据集身份文件 | `datasets/manifests/` |
| Owner明确要求的单次实验报告 | `analysis/pXX_*.md`；不自动转 HTML |
| 非平凡教训 | `docs/learnings/`（只增不改） |
| 归档仓的历史结论 | `experiments/historical/` |
| 大体积产物（图片/权重/runs） | `archive/consolidated/`，**不入 git** |
| 监控、行情服务、提醒与独立模拟 | `yoyo/monitor/` |
| 原生应用、共享组件与桌面图表 | `yoyo/discipline_app/native/` |
| 现行任务细则、策略族与版本导航 | `docs/rules/`、`docs/strategies/` |
| 架构决策与只读历史交接 | `docs/decisions/`、`docs/archive/handoff/` |

`src/` 只保留转发，新增 Python 业务实现进 `yoyo/`。新实验放在 `experiments/active/<experiment_id>/`，不另开仓或目录体系。历史回迁前的兄弟仓曾导致导入与渲染来源漂移，执行前检查模块解析位置。

## 3. 架构：四层 + 契约

```
                    yoyo/contracts/        ← 所有层都可以 import
                    yoyo/data/             ← 所有研究层都可以 import
                          ↑
   L1 detection  →  L2 judgment  →  L3 backtest  →  L4 execution
        （层与层之间禁止互相 import，只能经 contracts / data）
```

**这不是整洁问题。** 2026-08-03 有一个故障横跨 forward_scan、frozen 和 executor，
因为 L2 的事实（模型用什么坐标系训的）被 L1 的事实（这单做多还是做空）决定了，
而代码里没有任何东西反对。现在由 `tests/boundaries/test_layer_imports.py` 用 AST 强制。

### 契约模块

| 模块 | 管的语义 |
|---|---|
| `costs.py` | 成本路由表（owner 决策值，禁止调） |
| `outcomes.py` | 障碍/出场解算（**唯一实现**，同 bar TP/SL 抢先口径是 owner 决策） |
| `holdout.py` | 历史分界常量 `2026-05-04T00:00:00Z` 的唯一定义。为旧结果保持一致性，历史读取和使用不审批、不计次 |
| `pattern.py` | PatternEvent：时间语义 + 五条规则（见下） |
| `candidates.py` | CandidateProposal：proposal 不是 signal |
| `protocol.py` | ACTIVE bundle 的加载与 fail-closed 闸门 |
| `artifacts.py` | 注册表 schema |

### PatternEvent 的五条规则

1. `visible_end_at <= decision_at` —— 标注者不许看过判断的那根之后
2. 锚点必须落在自己的窗口内
3. `pattern_valid` 不许用「后来涨/跌了」来论证
4. `causal_onset_i` 必须有人给的 warrant，**框的右边界不算**
5. proposal 不是 gold —— `training_eligible` 需要人的来源

## 4. 实验生命周期

```
① 注册        写进 experiments/registry.yaml（question / single_variable / status: active）
② 建目录      experiments/active/<experiment_id>/
③ 先落 builder  提交生成器与测试，再跑生成器，再提交小型产物
              （产物 generated_at 早于 builder 入库时间 = 复现声明未经验证）
④ 跑          单变量：一次只改一个东西
⑤ 汇报        默认在对话中给结论、关键证据与必要限制；保留必要原始结果和复现信息
⑥ 回填注册表  status → accepted / rejected / inconclusive / superseded + result
⑦ learnings   非平凡问题跑 extract-approach，写 docs/learnings/
```

- 研究前查两份登记、具体配置、原数据与历史交接。小型工件进 `artifacts/registry.yaml`，大文件用已登记的原始路径。核验生成时间、builder 提交、环境、数据和参数是否一致。
- 证据对照见[研究规范](rules/research.md)。方向性结果需要匹配对照。置换只检验排序，无法排除整池方向收益。`evaluate_economic_gates()` 的对照组参数保持必填。模型 P3 见[路线图](../ROADMAP.md)，新策略按[框架与成本](rules/backtesting.md)。
- 结构变化、好得异常的结果、同一语义实现不一致时，先说明、核对、登记。阈值、障碍、成本、脉冲、生产切换、清账、真金和隔离授权按入口执行。历史结果的旧路径通过 [RESTRUCTURE_MAP](RESTRUCTURE_MAP.md) 对照。

## 5. 验证入口

从仓库根运行 `.venv/bin/python -m pytest tests -q` 或相关测试，确保导入本仓的 `yoyo`。环境契约和安装前检查见[工程规范](rules/engineering.md)。训练机、VPS、看板与服务入口需按现有部署核实，历史地址不作运行证明。

| 测试 | 防的是什么 | 代价已付过 |
|---|---|---|
| `tests/boundaries/test_layer_imports.py` | 层间越界 import | 2026-08-03 三文件横跨故障 |
| `tests/boundaries/test_yoyo_package_is_local.py` | `yoyo` 解析到仓外 | 迁一半和迁完了指标完全相同 |
| `tests/boundaries/test_no_cross_repository_bridges.py` | sys.path 出现兄弟仓 | 35 个脚本跑的是另一个仓的 render.py |
| `tests/boundaries/test_execution_bundle_only.py` | 未 promote 的模型进下单路径 | — |
| `tests/boundaries/test_experiment_isolation.py` | experiments/ 改动生产状态 | — |
| `tests/boundaries/test_bulk_archive_stays_out_of_git.py` | 20 GB 进 git / README 被一起忽略 | 目录级 ignore 杀死否定规则 |
| `tests/causality/test_future_mutation.py` | 特征偷看未来 | — |
| `tests/causality/test_holdout_boundary_is_single_valued.py` | 历史 holdout 常量漂移 | — |
| `tests/parity/test_migration_ledger_parity.py` | 迁入文件被改而没记账 | — |
| `tests/parity/test_duplicate_semantics.py` | 同语义多实现悄悄分叉 | ATR 播种差异待裁决 |
| `tests/contracts/test_known_conclusions.py` | 历史负面结论被改写 | 任务书里有四条没发生的「结论」 |

**测试红了先看它在说什么，不要先想怎么让它绿。** 上面每一条都是有人已经踩过的坑。

检查规范时另跑 `tests/boundaries/test_authoritative_docs.py`。回看[经验索引](LEARNINGS_INDEX.md)时以原证据和后续裁决为准。2026-08-30 已撤回用框在 200 根图内的位置推断人工看过未来的统计，不能再作样本资格证据。
