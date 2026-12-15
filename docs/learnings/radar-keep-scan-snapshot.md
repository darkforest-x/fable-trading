# 把行情新鲜度和用户保留的分析快照分开

- **问题**　15m 收盘会清空手动扫描的结果，临近收盘启动时还会取消正在进行的复核。
- **死胡同**　延长超时依旧可能打断用户。只缓存排序也不够，日后重新拉图会把新行情带入旧判断。
- **有效路径**　快照保存扫描截止时间、候选、收盘 K 线与复核结论。时钟只更新历史标记。重扫时暂存上一批，停止或失败时恢复，完整的空结果也能替换旧批次。
- **通用规则**　分开验证收线、开关面板、主动重扫和单币复核。读旧结果无需调用模型，同一快照的图和判断必须用同一批数据。
- **牵连**　[扫描会话](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MarketRadarSession.swift)、[单币复核](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/RadarDeepReview.swift)、[快照测试](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/RadarDeepReviewTests.swift)。
