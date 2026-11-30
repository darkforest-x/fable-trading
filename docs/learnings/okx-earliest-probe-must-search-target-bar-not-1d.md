# OKX 最早 K 线二分探测必须用目标周期自身且向 best 之前取页

- **问题**：为 K 线回放实现全历史「最早可用日期」探测时，首版使用 `1Dutc` 粗搜 + `after = best + 290 * step` 精锁，导致单元测试中 `12H` 最早时间晚了 2.5 天，且 `BTC-USDT-SWAP` 的 `5m` 创世日期存在被截断风险。
- **死胡同**：
  1. 先用 `1Dutc` 做 5 轮二分缩小 `[lo, hi]` 再切到目标周期——在 OKX 上同一合约不同周期的创世时间不一致（如 `BTC-USDT-SWAP` 的 `5m` 最早在 `2019-12-16`，而 `1Dutc` / `12Hutc` 晚数周），用 `1Dutc` 推进 `lo` 会把早期的 `5m` K 线直接裁掉。
  2. 最后一页用 `after = best + 290 * step, limit = 300`——OKX `history-candles` 的 `after` 返回的是**严格早于 `after` 的最新 300 根**，因此 `best + 290 * step` 实际覆盖 `[best - 10*step, best + 289*step]`，如果真实创世在 `best - 15*step` 就会被挤出窗口之外。
- **有效路径**：直接用目标周期的 `native_bar` 从 `listTime` 到 `now` 做纯二分（`limit=1`，最多 18 步收敛到 `< 240` 根以内，6 年 5m 仅需 ~12 次百字节请求），收敛后从 `cursor = best + 2 * step` 向前取 `limit=300`（最多 2 页直到不足 300 根），精确锁定目标周期的真实创世 K 线。
- **通用规则**：处理交易所分页 API 时，先按参数方向画出覆盖区间 `[after - limit*step, after)`，不要凭直觉加减偏移；跨周期的边界元数据不能互相替代。
- **牵连**：`yoyo/monitor/full_history_store.py`（`probe_earliest_ms`）、`yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/MonitorAPI.swift`（`probeOkxEarliestCandleMs`）、`tests/monitor/test_full_history_store.py`。
