# 看盘排序决定核对顺序，复核额度只限制送给 AI 的候选

- **问题**　面板显示全池快照数，实际只有第一批合约经过多周期核对。用户很容易把未处理的合约当成没有机会。
- **死胡同**　把首批从 12 个改成更大的固定数字仍会漏掉队尾。纽约周一建区间时，多个合约的三周期云方向同分，队列顺序会继承自选排序。价格排得靠前不能代表入场条件更完整。
- **有效路径**　常驻合约去重置顶，其余按快照优先级依次核对，缺摘要也保留。限制同时取数的合约数，逐项展示本地结果。全池结束后才选一次匿名候选，保留未送审的本地观察。区分已核对、缺数据和待查。切换面板只复用同一收盘时段、同一池和相同指标设置下的已完成结果。
- **通用规则**　用末位才出现最强候选的测试验证覆盖。常驻代表持续可见，不能制造信号或挤占复核名额。
- **牵连**　[排序](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/MarketRadar.swift)、[扫描](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/MarketRadarSession.swift)、[用例](../../yoyo/discipline_app/native/SpikeDesktop/SpikeDesktopTests/MarketRadarTests.swift)。
