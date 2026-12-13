# 数据

- 先查[实验登记](../../experiments/registry.yaml)、[产物登记](../../artifacts/registry.yaml)、实验配置和[交接](../../HANDOFF.md)。确认交易所和品类、时区、覆盖、缺口及可见时间。先查 `data/kline_fetched/` 已有文件，再考虑 `python3 -m src.data.fetch_okx`。K 线与 `forward_log.csv` 仅由 VPS 写。`data/` 不入 Git，`data/kline_cache` 只读。
- 冷数据沿用项目原路径。先检查 `/Volumes/Elements SE/MacData/zhangzc/` 挂载、软链接目标及真实读取。网页准入按 `data/crypto/_catalog/external_locations.json` 的磁盘身份和路径，其他迁移查 `data/_storage_migrations/` 的计划、收据和摘要。
- 普通搜索会跳过软链接。仅对已登记路径用 `rg --follow --files --hidden --no-ignore <原路径>`。旧脚本按登记位置适配。离线、改名或权限异常时说明暂不可读，保留原链接及索引，不能创建同名空目录或自动重建。
- Elements SE 迁移及可读性检查不做内容哈希，只按需查路径、大小、时间与实读。新结果写本机实验目录，文件名和 tag 带池名，不回写历史输入。
