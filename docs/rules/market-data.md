# 数据发现、迁移与复用

## 已迁移数据的发现与复用（owner，2026-10-16）

- 后续分析须主动复用已有数据与历史结果：先查 `experiments/registry.yaml`、`artifacts/registry.yaml`、相关实验配置和 `HANDOFF.md`，不要因普通文件搜索没有结果就重新下载、重新生成或认定数据丢失。
- Notion #52 已将冷数据迁至 `/Volumes/Elements SE/MacData/zhangzc/`，项目原路径保留软链接。分析继续使用原来的 `data/...`、`datasets/...`、`experiments/...` 等路径，系统会读取外盘文件；无需 Owner 每次提供新路径。网页数据集登记在 `data/crypto/_catalog/external_locations.json`，其他归档及单文件的精确来源/目标见 `data/_storage_migrations/*/` 下迁移计划、完成收据与 `summary.json`。
- `rg --files`、默认 `os.walk` 等不会递归进入目录软链接，不能据此判定数据不存在。先定位登记的原路径，再显式读取或在选定目录用 `rg --follow --files --hidden --no-ignore <原路径>` 查找；避免无目的地遍历整块外盘。
- 读取前确认 Elements SE 已挂载、原路径软链接目标存在；网页访问使用已登记的磁盘身份与路径准入。若外盘离线、改名或权限失效，明确说明暂不可读，保留链接与索引，不能创建同名空目录、清空登记或自动重建数据。
- 已迁移数据作为历史输入复用，新分析结果写入当前实验的本机目录，不覆盖历史结果。旧脚本若拒绝仓外真实路径或跳过软链接，应按已登记位置定向适配，不能声称所有历史脚本无需修改。
- Owner 明确要求 Elements SE 迁移及后续可读性检查**不做内容哈希检验**；按需检查路径、大小、时间和真实读取即可。旧验收文本不恢复此要求。与训练图完整性检查、既有契约测试分开。

## 写入边界

- `data/` 不入 Git。`data/kline_cache` 是旧项目缓存的只读软链接。K 线和 `forward_log.csv` 由 VPS 唯一写入，部署不推 `data/kline_fetched`。新数据沿用可断点续传入口 `python3 -m src.data.fetch_okx`，需要网络，遵守唯一写者限制。
- 数据不可用或结构改变要如实说明，不静默换源，不编造。区分历史 Binance 与前向 OKX、交易品类、时区、原始时间和可见时间。旧的 2026-05-04 切分常量不限制历史读取。
- **重跑 build_dataset 覆盖别的池的数据集** → 输出文件名必须带池名
  （`data/ma206/judgment_dataset_strict.csv` / `..._expanded.csv`），tag 必须带池名。
- **默认拉全部币种重新 fetch** → 先检查 `data/kline_fetched/` 已有 `okx_*_15m_*.csv`，
  fetcher 会自动跳过已完成币种。
- **默认「代码没变所以结果没变」** → 先比时间戳：产物 `generated_at` 早于
  `git log --diff-filter=A` 的 builder 首次入库时间 = 跑出它的代码不在 git 里，
  一切复现声明未经验证。**先提交 builder，再跑构建。**
  见 [经验原文](../learnings/artifacts-built-before-their-builder-landed.md)。
