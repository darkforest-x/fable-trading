# 执行与部署

- 先核对[逐次授权](../../AGENTS.md)与[阶段门](../../ROADMAP.md)。缺有效 `models/active_bundle.json` 时 `require_active_bundle()` 必须拒绝执行。无合格检测器保持 `detector=none`。promote owner_best、改 strict/expanded 预设、TP/SL 倍数或 ATR 下限须先获 Owner 批准。
- 实盘只扫 tip / tip-1 / tip-2 因果窗。用到核心后 K 线的模型不得进入 tip-smoke、forward、ACTIVE 或部署。输出时间记完整检测窗右端，另行接入须获批延迟预算和执行架构。
- 执行器 `max_signal_age_min`、TG 过滤、看板 `FRESH_DETECT_MIN` 同为 30min。调整附[延迟预算表](../learnings/freshness-gates-must-be-derived-from-pipeline-arithmetic.md)并三处同改。forward 脉冲 <15min，不加任务或扫描窗。`discover_wall` 或 `phase2_wall` 超过 600s 查因。
- K 线及 `forward_log.csv` 只由 VPS 写，`scripts/deploy_vps.sh` 不推 `data/kline_fetched`。
