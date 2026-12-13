# Spike 文档地图

## 先按问题找入口

| 想知道什么 | 唯一维护位置 |
|---|---|
| 做这件事前必须读什么、哪些动作需授权 | [AGENTS.md](../AGENTS.md) 的任务表。与 [CLAUDE.md](../CLAUDE.md) 除首行外相同，专项规范从表内进入 |
| 做到哪、卡在哪里、下一步允许做什么 | [HANDOFF.md](../HANDOFF.md) 顶部。旧交接进入[按日期归档的目录](archive/handoff/) |
| 各方向如何验收、模型阶段如何推进 | [ROADMAP.md](../ROADMAP.md) |
| 模块和数据放哪、一次实验怎样登记与验收 | [PROJECT_CHARTER.md](PROJECT_CHARTER.md) |

本页只做索引。通用偏好由用户级 `~/.codex/AGENTS.md` 管理。仓内保留必要的协作和权限底线，确保更换工具时仍可见。新增决定先确定影响范围，再改对应位置。具体版本进[策略档案](strategies/INDEX.md)，可复用教训进[经验索引](LEARNINGS_INDEX.md)，临时安排放交接或对应实验。按[工程规范](rules/engineering.md)同步入口并验证。

## 旧规范逐段去哪找

按重构前的 `git show 136b576908:AGENTS.md | cat -n` 查原文。表中的行号仅针对这个版本，旧文件中的“当前”和“本轮”均以当时为准。

| 原行号 | 内容 | 现行入口 |
|---|---|---|
| 1–4 | 项目与模型路线 | [章程](PROJECT_CHARTER.md) |
| 5–10 | 触价前评分 | [Allin3](strategies/allin/README.md) |
| 11–16 | 插针两档与观察账户 | [插针](strategies/wick/README.md) |
| 17–19 | 通知去重、暂停倍投 | [前向模拟](rules/paper-trading.md) |
| 20–25 | 宽度与影子行 | [宽度](strategies/breadth/README.md) |
| 26–41 | 费率、框架与复用 | [回测](rules/backtesting.md) |
| 42–47 | 周一原八户与显示评分 | [周一 1.618](strategies/monday-fib/README.md) |
| 48–70 | Stitch、Pine 例外、浏览器收尾 | [界面](rules/frontend.md)与 [Pine](rules/pine.md) |
| 71–81 | Notion 与记录模板 | [知识管理](rules/knowledge.md) |
| 82–100 | 委派、阶段、生产状态与导航 | [核心](../AGENTS.md)、[路线图](../ROADMAP.md)、[交接](../HANDOFF.md) |
| 101–109 | 冷数据发现与迁移 | [数据](rules/market-data.md) |
| 110–124 | 训练前核对与合成图边界 | [模型](rules/machine-learning.md) |
| 125–142 | 历史读取、时间切分、单变量、增强、版本 | [核心](../AGENTS.md)、[研究](rules/research.md)、[工程](rules/engineering.md) |
| 143–165 | 生产时序、权限与检测分流 | [运行安全](rules/live-trading.md)、[模型](rules/machine-learning.md) |
| 166–183 | 单仓单分支、层间契约 | [核心](../AGENTS.md)、[工程](rules/engineering.md) |
| 184–212 | 经济指标、对照、窗口与误判 | [研究](rules/research.md)、[P3](../ROADMAP.md) |
| 213–235 | 逐框标注、镜像与金标 | [模型](rules/machine-learning.md) |
| 236–249 | 复现、生成顺序、历史路径 | [数据](rules/market-data.md)、[知识管理](rules/knowledge.md) |
| 250–267 | 安全、Git 与忽略规则 | [运行安全](rules/live-trading.md)、[工程](rules/engineering.md) |
| 268–292 | 按需报告、研究证据与非方向性对照 | [知识管理](rules/knowledge.md)、[研究](rules/research.md) |
| 293–302 | 代码与隔离依赖 | [工程](rules/engineering.md) |
| 303–313 | 请示、异常排查与语言 | [核心](../AGENTS.md)、[研究](rules/research.md) |
| 314–326 | 注册、守门测试、ATR 分歧、四仓历史 | [章程](PROJECT_CHARTER.md)、[工程](rules/engineering.md)、[收敛验收](../reports/consolidation/FINAL_ACCEPTANCE.md) |
| 327–332 | Pine 版本及历史线 | [Pine](rules/pine.md) |
| 333–336 | 每个非平凡问题留一篇经验 | [知识管理](rules/knowledge.md) |

## 找原始证据

- 实验从 [实验登记](../experiments/registry.yaml)、[产物登记](../artifacts/registry.yaml) 和具体配置进入。四仓历史在 `experiments/historical/`。单次实验记录按 `analysis/p*_report.md` 检索。查看[分析索引](../analysis/INDEX.md)时保留原数字与路径，改名查[新旧路径表](RESTRUCTURE_MAP.md)。
- 研究背景见[架构](ARCHITECTURE.md)、[假设清单](RESEARCH_AGENDA.md)、[检测假设](RESEARCH_AGENDA_DETECT.md)、[形态定义](DENSE_CLUSTER_DEFINITION.md)、[协议修复](protocol_repair/README.md)。原方案及多变量授权见[项目计划](../PROJECT_PLAN.md)。
- 工具与运行参考包括[本机调试](LOCAL_DEBUG_TOOLS.md)、[桌面端](rules/desktop.md)、[执行保护](EXEC_PROTECTIONS_SPEC.md)、[待批观测方案](ops/VPS_OBSERVABILITY_PENDING.md)。设计文档不授予部署或下单权限。
- [原交接全文](archive/handoff/through-2026-11-30.md)、[已停用的 holdout 账本](HOLDOUT_LEDGER.md)和[过往委派说明](ops/CODEX_DELEGATION.md)只供追溯。历史记录中带日期的授权、审批与模型设置不套用到新任务。
