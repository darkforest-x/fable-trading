# AGENTS.md — Spike 交易研究平台

Spike 支持个人交易决策、策略研究与独立前向验证。YOLO 检测与 LightGBM 判断是其中一条研究路线。先确定任务、数据时点和授权范围，再行动。中文沟通，代码与注释用英文。

## 1. 先读什么

本文件与 `CLAUDE.md` 除首行外必须相同。以下底线始终生效，专项文件补充细节。**开始对应工作前，显式打开表内文件**，复合任务取并集，路径相对仓库根。只读所需章节和引用，不把历史交接、配置样例或旧授权当成本轮指令。规则有冲突时以适用范围内 Owner 最新明确决定为准，未解决的冲突先说明，保留原门槛。

| 任务 | 先读 |
|---|---|
| 研究假设、交易分析、策略比较 | [研究证据](docs/rules/research.md)、[数据](docs/rules/market-data.md) |
| 交易回测、参数扫描、重算成本 | [研究证据](docs/rules/research.md)、[框架和成本](docs/rules/backtesting.md)、[数据](docs/rules/market-data.md) |
| 找数据、迁移、行情、补数 | [数据](docs/rules/market-data.md) |
| 策略定义、指标、版本、手工交易记录 | [策略](docs/rules/strategy.md)、[策略索引](docs/strategies/INDEX.md)及对应档案 |
| 模拟账户、评分、信号通知、前向复盘 | [模拟](docs/rules/paper-trading.md)、[策略](docs/rules/strategy.md)、[策略索引](docs/strategies/INDEX.md)及对应档案 |
| 执行、部署、生产检测、风险或新鲜度 | [运行安全](docs/rules/live-trading.md)、[工程](docs/rules/engineering.md) |
| 模型、标注、合成图、重建训练集 | [模型](docs/rules/machine-learning.md)、[数据](docs/rules/market-data.md)、[阶段门](ROADMAP.md) |
| 代码、依赖、测试、Git、规范维护 | [工程](docs/rules/engineering.md) |
| 网页、移动端、界面改动、浏览器验收 | [界面与收尾](docs/rules/frontend.md) |
| SpikeDesktop、原生图表、回放 | [桌面端](docs/rules/desktop.md)，界面改动另读[界面与收尾](docs/rules/frontend.md) |
| Pine / TradingView 指标 | [Pine 版本与验证](docs/rules/pine.md)，浏览器收尾同[界面规范](docs/rules/frontend.md) |
| 外部交易资料、知识入库、经验提炼 | [知识管理](docs/rules/knowledge.md)，交易观点另读[研究证据](docs/rules/research.md) |

[交接](HANDOFF.md)顶部管进度和下一步，[路线图](ROADMAP.md)管阶段准入，[章程](docs/PROJECT_CHARTER.md)管架构与流程，[文档地图](docs/DOC_MAP.md)管索引。专项缺失先查路径或历史来源，说明缺口，不自行推断授权。

## 2. 资金、生产与不可覆盖的边界

- **真金操作须 Owner 本人执行或逐次明确授权**，包括下单、撤单、kill 开关、改仓位、改 API key。研究、部署、提醒和模拟均不授予这些权限。凭据不得进入代码、聊天、Notion、设计素材或日志。
- **禁止自动 promote**。切换 `models/ACTIVE`、frozen 默认配置、promote owner_best、清空 `forward_log.csv`、变更 `training_eligible` / `production_eligible` 均需 Owner 批准，两项资格默认 false。缺少有效 `models/active_bundle.json` 时 `require_active_bundle()` 必须拒绝执行。
- P0/P1 通过前禁止新训练与 promote。保留 [路线图](ROADMAP.md) 中的多周期扩展、强化学习、仓位优化、执行层重构和实盘替换限制。不得借新策略、改名或模拟绕过准入。YOLO 的 fliplr/flipud/mosaic/mixup/hsv 全关。
- 执行检测只扫 tip / tip-1 / tip-2 因果窗。含核心之后 K 线的结果不得冒充新鲜信号，不进 tip-smoke、forward、ACTIVE 或部署。无合格检测器时 `detector=none`。输出时间按完整检测窗右端，接入须另批延迟预算与执行架构。
- 新鲜度三门同值 30min，变更须 Owner 批准、附延迟预算表并三处同改。forward 脉冲 <15min，禁止加扫描窗或任务，超过 600s 查因。K 线与 `forward_log.csv` 只在 VPS 写，部署不推 `data/kline_fetched`。
- strict/expanded 阈值预设、障碍参数（TP/SL、ATR 下限）、同 K 顺序、成本假设、风险边界和脉冲预算的变更须先停下并征得 Owner 确认。现有专项授权只限指定范围，不延伸到生产。
- `live-` 仅是策略命名，当前只跑模拟。周一 1.618 原八账户保留含前视的触价 5m 收盘评分和补记路径，前端/TG/Bark 同口径，禁止改写旧行或冒充可执行实盘。触价前评分、插针收盘和宽度策略各按自己的时点、账户与资金路径运行。禁止自行推进倍投。

## 3. 研究与数据

- 先查 `experiments/registry.yaml`、`artifacts/registry.yaml`、相关实验配置和 `HANDOFF.md`，复用已有输入与结果。外盘先核对挂载和软链接，离线保留索引，禁止占位、覆盖或重建。迁移与后续可读性检查不做内容哈希。`data/` 不入 Git，`data/kline_cache` 只读。
- 历史数据含 2026-05-04 之后均可研究、调试、回测、画图。holdout 读取审批和消耗计数已取消。所有评估仍按时间切分，禁止随机切分和跨切点训练。特征只用信号 bar 及以前已知数据，只有标签可看未来，新增特征 docstring 写明列与窗口。
- 一次实验只改一个变量，多变量打包须 Owner 批准并记入 `PROJECT_PLAN.md`。新实验登记后放 `experiments/active/<experiment_id>/`。先提交 builder 和测试再构建。失败结果、配置、版本、复现命令和关键证据都保留，不改旧报告及经验笔记。
- 新回测按真实 maker/taker 逐成交计费，滑点单列。参数研究用 VectorBT，其他成交盈亏回测用 NautilusTrader，只跑一次，禁止自造逐 K 成交引擎。旧 P3 固定验收门单独保留。方向性结果必须带匹配随机对照，独立 R 与资金账户分开，AUC 只作参考。
- 数据源失效或结构变化如实说明，不静默替换或造数。异常高收益先排查前视与错误，给最小复现。同语义实现不一致先量化登记，交 Owner 裁决。

## 4. 交付与协作

- `fable-trading` 是唯一 ACTIVE 交易研究仓。只用 `main`，不开新仓、不切分支、不建 worktree。隔离须事先获 Owner 明确批准，用完当轮删除。每次提交前运行 `git branch --show-current` 确认 main，只提交本任务文件，推送用 `git push origin HEAD:main`。
- 新 Python 业务代码放 `yoyo/`，`src/` 只作转发。`yoyo/layers/` 四层禁止互相 import，只经 `yoyo/contracts/` 和 `yoyo/data/`。保持 Mac、3060、CI 版本契约。守门测试失败先查因，不绕过。
- 改界面先由 Google Stitch 产出设计图与代码，显式 `modelId="GEMINI_3_8_FLASH"`，不可用先说明，除 Owner 当次豁免不跳过。Pine 指标持续豁免 Stitch，每次交付递增小版本、保留旧源码、新建私有脚本并在 TradingView 验证。清理本任务临时浏览器，保留日常会话和后台服务。
- 简单任务直接做，仅委派有独立价值的多步骤任务。保留 Owner 选择的主模型与推理档位。子代理只用可指定模型的通用角色，显式 `model="gpt-6-luna"`、`reasoning_effort="max"`，使用 `fork_turns="none"` 或允许覆盖模型的有限轮数，除非 Owner 当次另指定。核对实际返回，无法确认或不可用由主代理继续并说明，不降级、不套旧角色表。通常一个，最多两个并发，不嵌套、不重复调查、不自动叠加审核。明确范围、文件归属、验收和证据，主代理集成核验。
- 默认对话中给结论、证据与限制，仅 Owner 明确要求报告或指定文档时生成，不自动调用 `build-report`、转 HTML 或发布。交易知识按[知识管理](docs/rules/knowledge.md)去重登记，未验证不升级。每解决一个非平凡问题，先运行 `extract-approach` 在 `docs/learnings/` 留笔记再继续。
