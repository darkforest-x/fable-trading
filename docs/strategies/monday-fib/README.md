# 周一 1.618 · 原八个模拟账户

## 周一1.618模拟盘与显示评分＝原回测（owner，2026-10-31）

- Owner 多次明确：模拟盘账户（spike、v3add20、allin3、60m、5m、v3、v3add、v3lock）**就用原回测口径（含前视）**；前端、TG、Bark 显示的评分必须和回测一致。不要把模拟盘换成"触及前评分"版本，也不要再把它说成实盘可执行版本。
- 实现：触及先记 `pending_score`，触及那根 5m 收盘后按回测定义（含该 K 线）评分，按 1.618 在触及分钟补记成交并补跑中间的 1m K 线；通知 90 秒时效从该 5m 收盘起算。10-31 前的旧行保留触及前评分（`score_basis` 为空），不改写。
- 这些账户是回测的前向复刻，不是可下单的实盘策略；实盘可执行性另行研究，不得用模拟盘结果冒充。

## 对账入口

[原始账本实现](../../../yoyo/monitor/monday_reclaim_paper.py)中的 `KEYS`、`CONFIRM`、`ACCOUNT` 和 `LEGS` 映射账户与子腿。[评分配置](../../../yoyo/monitor/monday_reclaim_score.json)及 [v3 配置](../../../yoyo/monitor/monday_reclaim_v3.json)保留版本。历史起点可查 `exp-monday-limit-reclaim-recent-20261025-v1` 与 `exp-monday-limit-score-leak-audit-20261027-v1`。

- 60m、5m 在 API 中用 `60`、`5`。分别核对确认周期。v3 依分数改变目标，v3add 增加同父单的加仓腿，v3add20 使用固定槽位。不要把子腿统计成独立信号。
- spike 有 15m EMA 排序条件，v3lock 有独立的回收锁利偏移。原 allin3 与[触价前版本](../allin/README.md)的评分时点不同。逐版本查实际保护、同分钟顺序与费用。
- 读 `/api/monday-reclaim-paper` 和 `monday-reclaim-paper.sqlite3`，核对 `signals → positions → exits`。通知按[模拟规范](../../rules/paper-trading.md)合并。
