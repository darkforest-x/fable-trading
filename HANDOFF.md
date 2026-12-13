# 交接 · 2026-12-13

| 方向 | 已知状态和下一步 |
|---|---|
| 模型 | P0/P1，核对时无 `models/active_bundle.json`，没有获准运行的模型。继续定义、盲重复审核与逐框溯源，未过[阶段门](ROADMAP.md)不训练 |
| 模拟 | `live-tl4h-b3` 已接入，按[策略索引](docs/strategies/INDEX.md)分别核对各户。旧 V12.8、旧趋势线联合扫描和模拟开单后台刷新已停，不自行恢复 |
| 研究 | 12 月 [R1/R2](docs/strategies/trendline/README.md) 和 [M1](docs/strategies/playbook-m1/README.md) 有本机未提交的实验与登记。引用前核对具体配置、切片和原始行 |
| 数据 | 冷数据按[外盘规则](docs/rules/market-data.md)使用。11 月 11 日第三批迁移由 Owner 叫停，不自动续迁 |

## 待复核

- 本机 `com.fable.impulse-monitor` 在 `127.0.0.1:8766`。分查 `/api/health`、`/api/status` 与具体账户。12 月 13 日周一、趋势线、宽度 worker 报告存活。`/api/yolo-detect/schedules` 当时 1H 报 `okx_network_or_json_error`，日线 partial。先复核最新心跳和数据覆盖，不自动重启。
- `136b576908` 已有三项检查失败。[跨仓路径](tests/boundaries/test_no_cross_repository_bridges.py)命中仓内归档，[包解析](tests/boundaries/test_yoyo_package_is_local.py)未识别缺 `__init__.py` 的 scripts 目录，[CI 约束](tests/boundaries/test_ci_installs_from_requirements.py)缺少 `websockets==15.0.1`。

[11 月 30 日及以前的交接原文](docs/archive/handoff/through-2026-11-30.md)按当时仓库根路径读取。旧事项按日期归档，此处只保留仍需跟进的内容。
