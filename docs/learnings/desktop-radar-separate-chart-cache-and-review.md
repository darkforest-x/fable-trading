# 批量看盘要把行情覆盖、结构确认和 AI 复核分开

- **问题**　桌面图表的缓存只允许两个冷加载任务，按合约同时请求四个周期会把缺数据误报为没有结构。初次实测 12 个合约里有 10 个没拿齐。
- **死胡同**　增加等待时间只对已经排入加载任务的请求有效。自选快照里的已触发状态也可能来自上一周，无法用它代替收盘时刻的本地判定。
- **有效路径**　用自选快照排出核对顺序，分批复用主图的 OKX 公开读接口，缺页再走本地历史。按同一时刻逐周期验证连续收盘，交给主图 V3 重算。单列没有模型确认的云带触及。AI 只复核匿名特征，返回值限定为当批候选编号。
- **通用规则**　分别显示初筛覆盖、数据不足、实际核对和模型复核数量。换入回放或新一根 15 分钟线收盘后清除旧结果，避免实时行情混入回放。
- **牵连**　[行情与结构](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/MarketRadar.swift)、[匿名复核](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/RadarReview.swift)、[回归用例](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/MarketRadarTests.swift)。
