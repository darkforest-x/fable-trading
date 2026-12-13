# Spike 工作交接 · 2026-12-13（北京时间）

这里记录最近核实的进度、待决问题和下一步。先按 [AGENTS.md](AGENTS.md) 读任务所需规则。版本、数值和服务状态会变化，行动前以当前工作区、原始结果和只读运行状态复核。

## 从这里继续

| 工作方向 | 最近核对的状态 | 下一步和限制 |
|---|---|---|
| 模型 | 仍处于 P0 语义稳定性、P1 金标准备。核对时没有 `models/active_bundle.json`，L4 路径无获准运行的模型 | 可做定义、重复标注与逐框来源核验。未过门不训练、不 promote，见[路线图](ROADMAP.md) |
| 规则研究 | 11 月的 B3 已获准独立前向模拟。12 月本机出现突破回踩与 M1 研究 | 先按实验 ID 查配置与结果。独立交易、资金账户、提醒和前向结清分开，不把未登记或事后挑选的结果晋级 |
| 模拟账户 | 周一原八户、触价前、插针、宽度、云带与趋势线有各自账本或回放入口 | 查[策略索引](docs/strategies/INDEX.md)，按账户检查开关、起始时间、计资、跳过与补资，配对分析不能把同源信号当独立证据 |
| 个人交易与客户端 | 原生桌面端在 `136b576908` 加入工作区设置持久化、8H、Fib OTE、M2-A 需求区扩展、全局回放和 Bybit BTCUSD 资金费率窗格 | [桌面端入口](docs/rules/desktop.md)。回放、盘中报警、收盘确认和交易记录各自核对 |
| 规范 | 核心入口、专项规则、策略档案和经验索引分开维护 | 新约束先找职责归属，见[地图](docs/DOC_MAP.md)。历史决定不作新的实盘授权 |

## 研究线索与证据边界

- 2026-11-30 接入 `live-tl4h-b3`（9560），对照 combo 与 l3。来自 `exp-breadth-alarm-then-1h-break-long-20261126-v1`。报警后 72h、BTC 4H 绿云与 1H 首破同时成立才考虑，完整条件见[趋势线档案](docs/strategies/trendline/README.md)。保留样本外对随机的周聚类 p=0.252 与 Binance/OKX 报警差异。历史小册与独立模拟本金不串账。
- 2026-12-02 `exp-trendline4h-break-retest-20261202-v1` 区分首次回踩与整理后再突破，需分别核对三角支撑、BTC 环境、退出方式与资金压力情景。不能把独立 R 直接换成有限槽位账户表现。
- 2026-12-06 `exp-playbook-m1-swing-msb-sd-20261206-v1` 与 `exp-playbook-m1-retest-refinement-20261206-v2` 比较挂单与收盘拒绝。v2 是看过 v1 之后的改进，见 [M1 档案](docs/strategies/playbook-m1/README.md)。12 月两类研究在本次核对时有本机未提交的实验目录和注册表改动，在其他检出环境先确认文件存在。只按版本、切片和成本情景完全对应的原始行引用；登记摘要缺少对应原始行时标明待核。
- 上述线索不含训练、生产或真金准入决定。要找既有失败实验、10 月历史缺口、仓位特例与此前审批，先查登记与[历史交接](docs/archive/handoff/through-2026-11-30.md)。

## 运行核查

- 本机监控服务 `com.fable.impulse-monitor` 的 HTTP 入口为 `127.0.0.1:8766`。查 `/api/health` 与 `/api/status` 时分开看服务存活、扫描器状态、数据与模型就绪。2026-11-06 Owner 已停用旧 V12.8 扫描与确认、旧趋势线联合扫描及模拟开单后台刷新。保留旧账本、检查点与通知记录；不能因 `retired`、`market_ready=false` 或旧持仓尚在就擅自恢复。
- 12 月 13 日晚只读检查时，`/api/monday-reclaim-paper`、`/api/trendline-l3s1-paper`、`/api/breadth-paper` 的 worker 均报告存活。`live-breadth` 已在[模拟页](yoyo/monitor/static/monday-reclaim-paper.js)列出。接口有返回不代表数据完整或策略已成交。
- 独立巡检 `/api/yolo-detect/schedules` 当时有心跳，1H 最近任务报 `okx_network_or_json_error`，日线为 partial。复核时先读最新一次任务时间、错误与不可用标的数；不要把历史异常当作当前故障，也不要自动重启。
- 研究冷数据已按 Notion #52 迁往 Elements SE，继续使用原路径与登记。先查[数据规则](docs/rules/market-data.md)和 `data/_storage_migrations/` 的对应收据。2026-11-11 的第三批由 Owner 中途叫停，未迁移的原件保留，不自动续迁。

## 已知工程问题

2026-12-13 扩展检查发现三项既有失败，可按下表复核。相关文件与 `136b576908` 一致，均未在规范重构里调整。

| 检查 | 已定位现象 |
|---|---|
| [跨仓路径](tests/boundaries/test_no_cross_repository_bridges.py) | `ma_morphology_reuse_recover.py` 引用仓内归档 `archive/consolidated/yoyo-trading`，被识别为兄弟仓路径 |
| [本仓包解析](tests/boundaries/test_yoyo_package_is_local.py) | `test_service_port_ownership.py` 导入 `yoyo.discipline_app.scripts`。本机脚本存在，该目录没有检查所需的 `__init__.py` |
| [依赖锁](tests/boundaries/test_ci_installs_from_requirements.py) | `requirements.txt` 指定 `websockets==15.0.1`，`constraints-ci.txt` 缺同名条目 |

## 历史与维护

[截至 2026-11-30 的完整原文](docs/archive/handoff/through-2026-11-30.md)按原字节归档，旧相对路径以原仓库根为基准。按日期或实验 ID 定向检索，勿将整份历史作为启动指令。后续只更新当前条目，旧事项连同日期和依据转入 `docs/archive/handoff/`，保留旧记录，不在其他文件复制状态表。
