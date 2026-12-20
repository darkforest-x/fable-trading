# CLAUDE.md — Spike

中文沟通，代码和注释用英文。默认直接答复，不自动调用 `build-report` 或发布，明确要求才生成报告。仅在 Owner 明确要求写入 Notion 时，按指定范围创建或更新页面。按任务读对应专项，跨任务合并读取。历史记录不授予新权限。

Owner 已明确要求 macOS Spike 每次重大升级都在 Spike Notion 写详细版本说明，按[界面规范](docs/rules/frontend.md)执行。此要求仅限该产品的重大升级说明。

## 始终遵守

- 真金下单、撤单、kill 开关、改仓位或 API key，须 Owner 本人操作或逐次明确授权。凭据不外传。`live-` 只跑模拟。周一原八户保留含前视的触价收盘评分，不改旧行，不作实盘依据。
- P0/P1 通过前禁止新训练与 promote，完整限制见[阶段门](ROADMAP.md)。禁止自动 promote、切换 ACTIVE 或 frozen、清空 forward_log。`training_eligible` 和 `production_eligible` 默认 false。以上变更及阈值预设、障碍、同 K 顺序、成本、风险、新鲜度和脉冲预算调整须先获 Owner 批准。
- 禁止随机切分、跨切点训练与特征前视。所有历史数据可用，holdout 读取审批和消耗计数已取消。单变量实验，多变量须先批准并记入 `PROJECT_PLAN.md`。保留失败结果，数据缺失或结构变更须说明，不造数、不静默换源。
- 新回测按实际费率计费，参数扫描用 VectorBT，其他成交盈亏用 NautilusTrader，不自写逐 K 引擎。方向性结果带匹配随机对照。
- 仅用本仓 `main`，不开新仓或分支、不建 worktree。隔离须提前批准，当轮清理。每次提交前用 `git branch --show-current` 确认 main，只提交自己的改动，`git push origin HEAD:main`。

## 按任务查规则

| 任务 | 开始前读 |
|---|---|
| 研究、策略比较、回测、参数扫描 | [研究与成本](docs/rules/research.md)、[数据](docs/rules/market-data.md) |
| 行情、找数据、迁移 | [数据](docs/rules/market-data.md) |
| 模拟账户、评分、通知、模拟复盘 | [模拟](docs/rules/paper-trading.md)、[对应策略](docs/strategies/INDEX.md) |
| 执行、部署、生产检测 | [实盘纪律](docs/rules/live-trading.md)、[工程](docs/rules/engineering.md) |
| 模型、合成图、标注、训练集 | [模型](docs/rules/machine-learning.md)、[数据](docs/rules/market-data.md)、[阶段门](ROADMAP.md) |
| 代码、测试、依赖、规范 | [工程](docs/rules/engineering.md) |
| 界面、SpikeDesktop、TradingView、浏览器 | [界面与 Pine](docs/rules/frontend.md)。界面先走 Stitch，Pine 指标豁免 |
| 外部资料、交易复盘、Notion | [交易知识](docs/rules/research.md#交易知识) |
| 手工交易、架构、实验登记 | [章程](docs/PROJECT_CHARTER.md) |

查进度看[交接](HANDOFF.md)，查旧资料看[地图](docs/DOC_MAP.md)。每解决一个非平凡问题，先用 `extract-approach` 在 `docs/learnings/` 留一篇笔记。

## 委派

保留主模型与档位。简单任务自己做。仅委派有独立价值的多步骤工作，明确范围、写入归属、验收和证据。通常一个，最多两个并发，不嵌套、不重复调查或堆叠审核。主代理负责决策、集成与核验。

除非 Owner 当次另指定，仅用通用角色显式设置 `model="gpt-6-luna"`、`reasoning_effort="max"`、`fork_turns="none"` 或可覆盖模型的有限轮数。必须核实返回的模型与档位，无法核实或不可用就由主代理完成并说明，不降级、不套用旧模型表。
