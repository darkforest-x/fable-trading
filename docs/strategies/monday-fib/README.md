# 周一 1.618 · 原八户

仅复刻原回测，含前视。触价先记 `pending_score`，触价 5m 收盘后含该 K 线评分，按 1.618 在触及分钟补记并重放中间 1m。前端、TG、Bark 使用同一评分。2026-10-31 前 `score_basis` 为空的旧行保留触价前评分，不改写。

[账本](../../../yoyo/monitor/monday_reclaim_paper.py)的 `KEYS`、`CONFIRM`、`ACCOUNT`、`LEGS` 定义子腿。60m、5m 对应 `60`、`5`。v3 按分改目标，v3add 加仓，v3add20 固定槽位，spike 有 15m EMA 排序，v3lock 有锁利偏移。allin3（5060）与[触价前版](../allin/README.md)分别核算。

[评分](../../../yoyo/monitor/monday_reclaim_score.json) · [v3](../../../yoyo/monitor/monday_reclaim_v3.json) · `/api/monday-reclaim-paper` · `monday-reclaim-paper.sqlite3`
